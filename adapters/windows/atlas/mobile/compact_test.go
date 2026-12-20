package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

var fakeBoard = fmt.Sprintf(`{"sessions":[{"id":"local","agent":"Codex","title":"NEVER_SHOW","events":[[%[1]d,"request","NEVER_SHOW timeline"],[%[1]d,"file","NEVER_SHOW"]]}],"links":[{"at":%[1]d,"sender":"local","origin":"Codex","target":"DeepSeek","state":"Attempt","token":"NEVER_SHOW"}],"board":{"scanned":%[1]d,"projects":[
 {"id":"project1","name":"Demo Alpha","tasks":[{"milestone":"版本交付","title":"复核交接","status":"review","owner":"Codex","evidence":"NEVER_SHOW","action":"检查手机显示","changes":[[%[1]d,"Codex","active","Codex","review"]]},{"milestone":"版本交付","title":"提出方案","owner":"DeepSeek","status":"accepted","result":"建议按阶段归纳"}],"activity":[{"sid":"local","agent":"Codex","signal":"Reply recorded","at":1,"title":"NEVER_SHOW"}]},
 {"id":"project2","name":"Demo Bravo","tasks":[{"status":"accepted","owner":"Antigravity"}]},
 {"id":"project3","name":"NEVER_SHOW","tasks":[],"activity":[{"agent":"DeepSeek","at":2,"signal":"Working"}]}
]}}`, time.Now().UnixMilli())

func TestCompact(t *testing.T) {
	parse := func(input string) packet {
		t.Helper()
		p, e := summarize([]byte(input))
		if e != nil {
			t.Fatal(e)
		}
		return p
	}
	var cache versionCache
	a := cache.delta(parse(fakeBoard), "")
	b, _ := json.Marshal(a)
	if len(a.Projects) != 2 || len(a.Agents) != 2 || bytes.Contains(b, []byte("NEVER_SHOW")) {
		t.Fatal("projection")
	}
	newer := parse(fakeBoard)
	newer.Scanned++
	idle := cache.delta(newer, a.Version)
	if len(idle.Projects) != 0 || idle.Version != a.Version {
		t.Fatal("unchanged")
	}
	next := strings.Replace(fakeBoard, "review", "blocked", 1)
	diff := cache.delta(parse(next), a.Version)
	if len(diff.Projects) != 1 || diff.Base != a.Version || diff.Projects[digest("project1")].Owners["Codex"]["blocked"] != 1 {
		t.Fatal("delta")
	}
	fresh := cache.delta(parse(next), "unknown")
	if fresh.Base != "" || len(fresh.Projects) != 2 {
		t.Fatal("cache miss")
	}
	empty := parse(`{"board":{"projects":[]}}`)
	if len(cache.delta(empty, diff.Version).Removed) != 2 {
		t.Fatal("remove")
	}
	for i := 0; i < 18; i++ {
		cache.delta(parse(strings.Replace(fakeBoard, "Alpha", fmt.Sprint(i), 1)), "")
	}
	if len(cache.order) > 16 || len(cache.rows) > 16 || cache.delta(parse(next), a.Version).Base != "" {
		t.Fatal("cache retention")
	}
	unsafe := parse(strings.Replace(fakeBoard, "Demo Alpha", "</script><img src=x>", 1))
	raw, _ := json.Marshal(unsafe)
	if bytes.Contains(raw, []byte("</script>")) {
		t.Fatal("HTML injection")
	}
	if _, err := summarize([]byte("{}")); err == nil {
		t.Fatal("missing board mistaken for zero")
	}
}
func TestRepair(t *testing.T) {
	p, err := summarize([]byte(strings.Replace(fakeBoard, `"name":"Demo Alpha"`, `"name":"Demo Alpha","issues":[{"line":4,"code":"status"}]`, 1)))
	if err != nil || !p.Partial || len(p.Projects) != 1 || p.Projects[digest("project2")].Name != "Demo Bravo" {
		t.Fatal("damaged table should not contribute to totals")
	}
}

func TestEncoding(t *testing.T) {
	raw := bytes.Repeat([]byte("project data "), 250)
	for _, enc := range []string{"gzip", "br, GZip; q=1", "gzip;q=0", "br", ""} {
		w := httptest.NewRecorder()
		r := httptest.NewRequest("GET", "/", nil)
		r.Header.Set("Accept-Encoding", enc)
		sendBody(w, r, raw)
		compressed := w.Header().Get("Content-Encoding") == "gzip"
		if compressed != (enc == "gzip" || enc == "br, GZip; q=1") {
			t.Fatal(enc)
		}
		data := w.Body.Bytes()
		if compressed {
			z, err := gzip.NewReader(w.Body)
			if err != nil {
				t.Fatal(err)
			}
			data, err = io.ReadAll(z)
			if err != nil {
				t.Fatal(err)
			}
			z.Close()
		}
		if !bytes.Equal(data, raw) {
			t.Fatal("payload changed")
		}
	}
}
func TestCompactSize(t *testing.T) {
	if os.Getenv("CHECK_ATLAS") != "1" {
		t.Skip()
	}
	dir := filepath.Join(os.Getenv("LOCALAPPDATA"), "AgentAtlas", "Tailscale")
	var sizes []int
	for _, path := range []string{"/", "/history"} {
		data, e := fetch(t.Context(), dir, path)
		if e != nil {
			t.Fatal(e)
		}
		sizes = append(sizes, len(data))
	}
	d := dashboard{dir: dir}
	run := func(path, base string) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		r := httptest.NewRequest(http.MethodGet, path, nil)
		r.Header.Set("Accept-Encoding", "gzip")
		r.Header.Set("X-Atlas-Base", base)
		d.compact(w, r)
		return w
	}
	home := run("/", "")
	if home.Code != 200 || home.Header().Get("Content-Encoding") != "gzip" || len(d.versions.order) != 1 {
		t.Fatal("compact home failed")
	}
	key := d.versions.order[0]
	delta := run("/changes", key)
	if delta.Code != 204 && delta.Code != 200 {
		t.Fatal("changes failed")
	}
	t.Logf("Old HTML %d, old JSON %d, compressed home %d, projects %d, next poll %d (%d bytes)", sizes[0], sizes[1], home.Body.Len(), len(d.versions.rows[key])-1, delta.Code, delta.Body.Len())
	z, e := gzip.NewReader(home.Body)
	if e != nil {
		t.Fatal(e)
	}
	page, e := io.ReadAll(z)
	z.Close()
	if e != nil {
		t.Fatal(e)
	}
	_, tail, ok := bytes.Cut(page, []byte(`id="initial">`))
	if !ok {
		t.Fatal("bootstrap")
	}
	data, _, _ := bytes.Cut(tail, []byte("</script>"))
	var s packet
	if json.Unmarshal(data, &s) != nil || s.Version != key {
		t.Fatal("bad live bootstrap")
	}
	var steps, history, activity, subjects int
	for _, p := range s.Projects {
		steps += len(p.Steps)
		activity += len(p.Log)
		for _, st := range p.Steps {
			history += len(st.History)
		}
	}
	for _, e := range s.Talks {
		if e.Kind != "通信自检" && !strings.HasPrefix(e.Text, "仅有调用") {
			subjects++
		}
	}
	t.Logf("steps %d, recorded changes %d, topic-bearing exchanges %d, session events %d", steps, history, subjects, activity)
}
