package main

import (
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"tailscale.com/ipn/ipnstate"
	"tailscale.com/types/key"
)

// Exercise browser origin handling using only fake device and monitor data.
func TestMobileBrowser(t *testing.T) {
	if os.Getenv("ATLAS_BROWSER_TEST") != "1" {
		t.Skip()
	}
	dir := filepath.Join(t.TempDir(), "Tailscale")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	if err := save(filepath.Join(dir, "pair.json"), binding{Code: "1234567890"}); err != nil {
		t.Fatal(err)
	}
	sim := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte(fakeBoard))
	}))
	defer sim.Close()
	port, _ := strconv.Atoi(strings.Split(sim.URL, ":")[2])
	if err := save(filepath.Join(dir, "..", "monitor.json"), map[string]any{"port": port, "key": strings.Repeat("B", 32)}); err != nil {
		t.Fatal(err)
	}
	for _, device := range []string{"phone", "tablet", "shadowrocket", "ipad"} {
		if device == "ipad" {
			if err := save(filepath.Join(dir, "shadowrocket-ipad.json"), tabletBinding{Primary: "test/phone", Target: "test/ipad", Code: "0521654987", Expires: time.Now().Unix() + 120}); err != nil {
				t.Fatal(err)
			}
		}
		if device == "shadowrocket" {
			if err := save(filepath.Join(dir, "shadowrocket.json"), tabletBinding{Primary: "test/phone", Target: "test/shadowrocket", Code: "0421654987", Expires: time.Now().Unix() + 120}); err != nil {
				t.Fatal(err)
			}
		}
		if device == "tablet" {
			if err := save(filepath.Join(dir, "tablet.json"), tabletBinding{Primary: "test/phone", Code: "0321654987", Expires: time.Now().Unix() + 120}); err != nil {
				t.Fatal(err)
			}
		}
		d := &dashboard{dir: dir, identify: func(*http.Request) string { return "test/" + device }}
		server := httptest.NewServer(d)
		cmd := exec.Command("node", "browser_test.cjs", server.URL, device)
		out, err := cmd.CombinedOutput()
		server.Close()
		t.Log(device, string(out))
		if err != nil {
			t.Fatal(err)
		}
	}
}

func TestPhone(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "Tailscale")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	var calls atomic.Int32
	key := strings.Repeat("A", 32)
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		if !strings.HasPrefix(r.RequestURI, "/"+key+"/") || r.Header.Get("Cookie") != "" || r.Header.Get("Authorization") != "" {
			t.Error("bad forwarding")
		}
		w.Write([]byte(fakeBoard))
	}))
	defer backend.Close()
	port, _ := strconv.Atoi(strings.Split(backend.URL, ":")[2])
	if err := save(filepath.Join(root, "monitor.json"), map[string]any{"port": port, "key": key}); err != nil {
		t.Fatal(err)
	}
	p := filepath.Join(dir, "pair.json")
	if err := initial(p); err != nil {
		t.Fatal(err)
	}
	var b binding
	if read(p, &b) != nil || len(b.Code) != 10 {
		t.Fatal("binding")
	}
	phone := ""
	d := &dashboard{dir: dir, identify: func(*http.Request) string { return phone }}
	test := func(method, path, body, origin string, code int, want string) {
		t.Helper()
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		r.Header.Set("Cookie", "abc")
		r.Header.Set("Authorization", "abc")
		if origin != "" {
			r.Header.Set("Origin", origin)
		}
		w := httptest.NewRecorder()
		d.ServeHTTP(w, r)
		if w.Body.Len() == 0 || w.Header().Get("Content-Type") == "" {
			t.Errorf("%s %s empty or untyped response", method, path)
		}
		if w.Code != code || !strings.Contains(w.Body.String(), want) {
			t.Errorf("%s %s expected %d, got %d", method, path, code, w.Code)
		}
	}
	test("GET", "/", "", "", 403, "")
	phone = "1/phone"
	test("GET", "/", "", "", 200, "配对")
	test("GET", "/changes", "", "", 403, "")
	test("GET", "/health", "", "", 404, "")
	test("POST", "/pair", "code="+b.Code, "http://other", 403, "")
	test("POST", "/pair", "code="+b.Code, "null", 403, "来源")
	test("POST", "/pair", "code=wrong", "", 403, "")
	test("POST", "/pair", "code="+b.Code, "", 429, "")
	d = &dashboard{dir: dir, identify: d.identify}
	test("POST", "/pair", "code="+b.Code, "", 303, "")
	test("POST", "/pair", "code="+b.Code, "", 303, "配对成功")
	if calls.Load() != 0 {
		t.Error("preauth data access")
	}
	if read(p, &b) != nil || b.Phone != phone || b.Code != "" {
		t.Error("pairing not persisted")
	}
	test("GET", "/", "", "", 200, "Demo Alpha")
	test("GET", "/history", "", "", 404, "")
	test("GET", "/full", "", "", 404, "")
	test("GET", "/changes", "", "http://other", 403, "")
	test("GET", "/changes", "", "", 200, "Demo Alpha")
	test("GET", "/history?x", "", "", 404, "")
	test("GET", "/../health", "", "", 404, "")
	phone = "1/second"
	test("GET", "/", "", "", 403, "")
	test("GET", "/changes", "", "", 403, "")
	test("POST", "/pair", "code="+b.Code, "", 403, "")
	if calls.Load() != 2 {
		t.Error("unwanted access")
	}
	original, err := os.ReadFile(p)
	if err != nil {
		t.Fatal(err)
	}
	tab := filepath.Join(dir, "tablet.json")
	invite := tabletBinding{Primary: "1/phone", Code: "0321654987", Expires: time.Now().Unix() - 10}
	if err := save(tab, invite); err != nil {
		t.Fatal(err)
	}
	test("POST", "/pair", "code="+invite.Code, "", 403, "过期")
	invite.Expires = time.Now().Unix() + 600
	if err := save(tab, invite); err != nil {
		t.Fatal(err)
	}
	test("GET", "/", "", "", 200, "配对这台平板")
	test("GET", "/changes", "", "", 403, "")
	test("POST", "/pair", "code="+invite.Code, "http://other", 403, "")
	// Simulate time passing since the successful phone submission.
	d.next = time.Time{}
	test("POST", "/pair", "code=1111111111", "", 403, "")
	test("POST", "/pair", "code="+invite.Code, "", 429, "")
	d.next = time.Time{}
	phone = ""
	test("POST", "/pair", "code="+invite.Code, "", 403, "")
	phone = "1/phone"
	test("GET", "/changes", "", "", 200, "Demo Alpha")
	phone = "1/second"
	test("POST", "/pair", "code="+invite.Code, "", 303, "配对成功")
	var extra tabletBinding
	if read(tab, &extra) != nil || extra.Device != phone || extra.Code != "" || extra.Expires != 0 {
		t.Fatal("tablet was not bound or code retained")
	}
	if now, err := os.ReadFile(p); err != nil || string(now) != string(original) {
		t.Fatal("primary changed")
	}
	d = &dashboard{dir: dir, identify: d.identify}
	test("GET", "/changes", "", "", 200, "Demo Alpha")
	phone = "1/phone"
	test("GET", "/", "", "", 200, "Demo Alpha")
	phone = "1/third"
	test("GET", "/", "", "", 403, "")
	test("GET", "/changes", "", "", 403, "")
	test("POST", "/pair", "code="+invite.Code, "", 403, "")
	phone = "1/second"
	if err := save(p, binding{Phone: "1/replaced"}); err != nil {
		t.Fatal(err)
	}
	test("GET", "/", "", "", 403, "")
	if err := save(p, binding{Phone: "1/phone"}); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(tab); err != nil {
		t.Fatal(err)
	}
	test("GET", "/changes", "", "", 403, "")
	phone = "1/phone"
	test("GET", "/changes", "", "", 200, "Demo Alpha")
	if calls.Load() != 6 {
		t.Error("unexpected data access")
	}
}
func TestCandidate(t *testing.T) {
	st := &ipnstate.Status{Self: &ipnstate.PeerStatus{UserID: 1}, Peer: map[key.NodePublic]*ipnstate.PeerStatus{
		key.NewNode().Public(): {UserID: 1, OS: "iOS", ID: "phone"},
		key.NewNode().Public(): {UserID: 1, OS: "iOS", ID: "tablet"},
		key.NewNode().Public(): {UserID: 1, OS: "iOS", ID: "sr", DNSName: "node.example."},
		key.NewNode().Public(): {UserID: 2, OS: "iOS", ID: "other"},
		key.NewNode().Public(): {UserID: 1, OS: "windows", ID: "work"},
	}}
	if got := candidates(st, "1/phone", "1/tablet"); len(got) != 1 || got[0] != (iosCandidate{"node", "1/sr"}) {
		t.Fatal(got)
	}
	st.Peer[key.NewNode().Public()] = &ipnstate.PeerStatus{UserID: 1, OS: "ios", ID: "other", DNSName: "node-1.example."}
	if got := candidates(st, "1/phone", "1/tablet", "1/sr"); len(got) != 1 || got[0] != (iosCandidate{"node-1", "1/other"}) {
		t.Fatal(got)
	}
	if len(candidates(st, "1/phone", "1/tablet")) != 2 {
		t.Fatal("expected both eligible devices")
	}
}

func TestShadowrocket(t *testing.T) {
	dir := t.TempDir()
	phone, tab, shadow := filepath.Join(dir, "pair.json"), filepath.Join(dir, "tablet.json"), filepath.Join(dir, "shadowrocket.json")
	put := func(path string, v any) {
		t.Helper()
		if err := save(path, v); err != nil {
			t.Fatal(err)
		}
	}
	put(phone, binding{Phone: "1/phone"})
	put(tab, tabletBinding{Primary: "1/phone", Device: "1/tab"})
	original, _ := os.ReadFile(phone)
	originalTab, _ := os.ReadFile(tab)
	invite := tabletBinding{Primary: "1/phone", Target: "1/sr", Code: "0000112233", Expires: time.Now().Unix() + 120}
	put(shadow, invite)
	d := &dashboard{dir: dir}
	check := func(id, method, path, body string, want int) {
		t.Helper()
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		w := httptest.NewRecorder()
		ok := d.paired(w, r, id)
		if ok != (want == 0) || !ok && w.Code != want {
			t.Fatalf("%s %s want=%d allowed=%v status=%d", id, path, want, ok, w.Code)
		}
	}
	form := "code=" + invite.Code
	check("1/phone", "GET", "/", "", 0)
	check("1/tab", "GET", "/changes", "", 0)
	check("1/other", "POST", "/pair", form, 403)
	check("1/sr", "GET", "/changes", "", 403)
	check("1/sr", "GET", "/", "", 200)
	invite.Expires = 1
	put(shadow, invite)
	check("1/sr", "POST", "/pair", form, 403)
	invite.Expires = time.Now().Unix() + 120
	put(shadow, invite)
	check("1/sr", "POST", "/pair", "code=1111111111", 403)
	check("1/sr", "POST", "/pair", form, 429)
	d.next = time.Time{}
	check("1/sr", "POST", "/pair", form, 303)
	var got tabletBinding
	if read(shadow, &got) != nil || got != (tabletBinding{Primary: "1/phone", Device: "1/sr"}) {
		t.Fatal("bad stored binding")
	}
	d = &dashboard{dir: dir}
	check("1/sr", "GET", "/changes", "", 0)
	check("1/other", "POST", "/pair", form, 403)
	check("1/other", "GET", "/", "", 403)
	originalSR, _ := os.ReadFile(shadow)
	ipad := filepath.Join(dir, "shadowrocket-ipad.json")
	put(ipad, tabletBinding{Primary: "1/phone", Target: "1/ipad", Code: "0001234567", Expires: time.Now().Unix() + 120})
	check("1/ipad", "GET", "/changes", "", 403)
	check("1/other", "POST", "/pair", "code=0001234567", 403)
	check("1/ipad", "POST", "/pair", form, 403)
	d.next = time.Time{}
	check("1/ipad", "POST", "/pair", "code=0001234567", 303)
	d = &dashboard{dir: dir}
	check("1/ipad", "GET", "/changes", "", 0)
	check("1/sr", "GET", "/changes", "", 0)
	check("1/other", "POST", "/pair", "code=0001234567", 403)
	check("1/other", "GET", "/", "", 403)
	for path, before := range map[string][]byte{phone: original, tab: originalTab, shadow: originalSR} {
		if after, err := os.ReadFile(path); err != nil || string(before) != string(after) {
			t.Fatal("original binding changed")
		}
	}
	put(phone, binding{Phone: "1/new"})
	check("1/ipad", "GET", "/", "", 403)
	check("1/sr", "GET", "/", "", 403)
	put(phone, binding{Phone: "1/phone"})
	check("1/ipad", "GET", "/", "", 0)
	if err := os.Remove(ipad); err != nil {
		t.Fatal(err)
	}
	check("1/ipad", "GET", "/", "", 403)
	check("1/sr", "GET", "/", "", 0)
	if err := os.Remove(shadow); err != nil {
		t.Fatal(err)
	}
	check("1/sr", "GET", "/", "", 403)
	check("1/phone", "GET", "/", "", 0)
	check("1/tab", "GET", "/", "", 0)
}

func TestMonitor(t *testing.T) {
	if os.Getenv("CHECK_ATLAS") != "1" {
		t.Skip()
	}
	for _, s := range []string{"/", "/history"} {
		b, err := fetch(t.Context(), filepath.Join(os.Getenv("LOCALAPPDATA"), "AgentAtlas", "Tailscale"), s)
		if err != nil || len(b) < 500 {
			t.Fatal("monitor fetch failed", s, err)
		}
		t.Log(s, len(b), "bytes")
	}
}
