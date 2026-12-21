package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func sampleTeam(now time.Time) teamFile {
	ts := now.UTC().Format(time.RFC3339)
	return teamFile{1, ts, ts, "ok", []teamRow{{"work", "春季校对", "复核书单", false}, {"personal", "版次核对", "检查新版本", false}}}
}

func TestTeamRoute(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "Tailscale")
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	write := func(p string, v any) {
		t.Helper()
		if err := save(p, v); err != nil {
			t.Fatal(err)
		}
	}
	write(filepath.Join(root, "team-shared.json"), sampleTeam(time.Now()))
	write(filepath.Join(root, "team.json"), map[string]string{"title": "PRIVATE_DESKTOP"})
	write(filepath.Join(dir, "team-shared.json"), map[string]string{"alias": "WRONG_ROOT"})
	pair := filepath.Join(dir, "pair.json")
	shadow := filepath.Join(dir, "shadowrocket.json")
	write(pair, binding{Phone: "test/main"})
	write(shadow, tabletBinding{Primary: "test/main", Device: "test/phone"})
	write(filepath.Join(dir, "tablet.json"), tabletBinding{Primary: "test/main", Device: "test/tablet"})
	write(filepath.Join(dir, "shadowrocket-ipad.json"), tabletBinding{Primary: "test/main", Device: "test/ipad"})
	var identity string
	d := dashboard{dir: dir, identify: func(*http.Request) string { return identity }}
	check := func(who, method, path, header, origin string, want int) {
		t.Helper()
		identity = who
		rec := httptest.NewRecorder()
		req := httptest.NewRequest(method, path, nil)
		if header != "" {
			req.Header.Set("X-Atlas-Team", header)
		}
		if origin != "" {
			req.Header.Set("Origin", origin)
		}
		d.ServeHTTP(rec, req)
		s := rec.Body.String()
		if rec.Code != want || strings.Contains(s, "春季校对") != (want == 200) || strings.Contains(s, "test/") ||
			strings.Contains(s, "PRIVATE_DESKTOP") || strings.Contains(s, "WRONG_ROOT") || !strings.Contains(rec.Header().Get("Cache-Control"), "no-store") {
			t.Fatalf("unexpected response %s %s %d", who, path, rec.Code)
		}
	}
	for _, id := range []string{"test/tablet", "test/ipad", "test/guest", ""} {
		check(id, "GET", "/team", "1", "", 403)
	}
	for _, id := range []string{"test/main", "test/phone"} {
		check(id, "GET", "/team", "1", "", 200)
	}
	check("test/main", "GET", "/team", "", "", 403)
	check("test/main", "GET", "/team", "1", "https://example.invalid", 403)
	for _, path := range []string{"/team?name=test", "/team/", "/history", "/team-shared.json", "/directory", "/team.json"} {
		check("test/main", "GET", path, "1", "", 404)
	}
	check("test/main", "POST", "/team", "1", "", 404)
	write(shadow, tabletBinding{Primary: "test/main", Target: "test/phone", Code: "1234567890", Expires: time.Now().Unix() + 30})
	check("test/phone", "GET", "/team", "1", "", 403)
	write(shadow, tabletBinding{Primary: "test/main", Device: "test/ipad"})
	check("test/ipad", "GET", "/team", "1", "", 403)
	write(shadow, tabletBinding{Primary: "test/main", Device: "test/phone"})
	write(pair, binding{Phone: "test/new"})
	check("test/phone", "GET", "/team", "1", "", 403)
	check("test/main", "GET", "/team", "1", "", 403)
	write(pair, binding{Code: "1234567890"})
	check("test/main", "GET", "/team", "1", "", 403)
}

func TestTeamSnapshot(t *testing.T) {
	root := t.TempDir()
	file := filepath.Join(root, "team-shared.json")
	now := time.Now().UTC().Truncate(time.Second)
	put := func(raw string) {
		if err := os.WriteFile(file, []byte(raw), 0600); err != nil {
			t.Fatal(err)
		}
	}
	var c teamCache
	if v := c.load(root, now); v.Status != "review" || len(v.Rows) != 0 {
		t.Fatal("empty")
	}
	b, _ := json.Marshal(sampleTeam(now))
	good := string(b)
	put(good)
	if v := c.load(root, now); v.Status != "ok" || len(v.Rows) != 2 {
		t.Fatal("valid file rejected")
	}
	for _, bad := range []string{"", good + "{}", strings.Replace(good, "{", `{"schema":1,`, 1),
		strings.Replace(good, "alias", "id", 1), strings.Replace(good, "role", "project", 1),
		strings.Replace(good, "work", "other", 1), strings.Replace(good, "false", "null", 1),
		strings.Replace(good, "春季校对", "【校对】原题", 1), strings.Replace(good, "复核书单", "file:///private", 1),
		strings.Replace(good, "复核书单", "00000000-0000-0000-0000-000000000000", 1),
		strings.Replace(good, "复核书单", "<img>", 1), strings.Replace(good, "复核书单", "x\x00", 1),
		strings.Replace(good, `"role":`, `"project":"SECRET","role":`, 1),
		strings.Replace(good, "春季校对", "SECRET", 1)[:10],
		strings.ReplaceAll(good, now.Format(time.RFC3339), now.Add(time.Hour).Format(time.RFC3339)), strings.Repeat("X", 512*1024+1)} {
		put(bad)
		if x := c.load(root, now); x.Status != "review" || len(x.Rows) != 2 || x.Rows[0].Alias != "春季校对" {
			t.Fatal("lost trusted cache")
		}
		var empty teamCache
		if v := empty.load(root, now); v.Status != "review" || len(v.Rows) > 0 {
			t.Fatal("invalid first sample")
		}
	}
	previous := strings.ReplaceAll(good, now.Format(time.RFC3339), now.Add(-time.Hour).Format(time.RFC3339))
	put(strings.Replace(previous, "春季校对", "过时记录", 1))
	if x := c.load(root, now); x.Rows[0].Alias != "春季校对" || x.Status != "review" {
		t.Fatal("rollback")
	}
	put(good)
	if x := c.load(root, now.Add(36*time.Hour)); x.Status != "offline" {
		t.Fatal("stale")
	}
	if err := os.Link(file, filepath.Join(root, "other.json")); err == nil {
		var fresh teamCache
		if len(fresh.load(root, now).Rows) > 0 {
			t.Fatal("linked")
		}
	}
}
