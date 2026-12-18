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
		w.Write([]byte("<h1>Mobile dashboard</h1>"))
	}))
	defer sim.Close()
	port, _ := strconv.Atoi(strings.Split(sim.URL, ":")[2])
	if err := save(filepath.Join(dir, "..", "monitor.json"), map[string]any{"port": port, "key": strings.Repeat("B", 32)}); err != nil {
		t.Fatal(err)
	}
	d := &dashboard{dir: dir, identify: func(*http.Request) string { return "test/phone" }}
	server := httptest.NewServer(d)
	defer server.Close()
	cmd := exec.Command("node", "browser_test.cjs", server.URL)
	out, err := cmd.CombinedOutput()
	t.Log(string(out))
	if err != nil {
		t.Fatal(err)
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
		w.Write([]byte("private"))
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
	test("GET", "/history", "", "", 403, "")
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
	test("GET", "/", "", "", 200, "private")
	test("GET", "/history", "", "", 200, "private")
	test("GET", "/history?x", "", "", 404, "")
	test("GET", "/../health", "", "", 404, "")
	phone = "1/second"
	test("GET", "/", "", "", 403, "")
	test("GET", "/history", "", "", 403, "")
	test("POST", "/pair", "code="+b.Code, "", 403, "")
	if calls.Load() != 2 {
		t.Error("unwanted access")
	}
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
