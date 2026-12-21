package main

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

// The existing paired check remains mandatory. Extra slots must never
// silently turn an iPad or a pending invitation into a phone.
func teamPhone(dir string, b binding, phone string) bool {
	if b.Phone == "" || b.Code != "" || phone == "" {
		return false
	}
	if b.Phone == phone {
		return true
	}
	var m tabletBinding
	if read(filepath.Join(dir, "shadowrocket.json"), &m) != nil || m.Primary != b.Phone || m.Device != phone || m.Target != "" || m.Code != "" || m.Expires != 0 {
		return false
	}
	for _, slot := range []string{"tablet.json", "shadowrocket-ipad.json"} {
		var tab tabletBinding
		err := read(filepath.Join(dir, slot), &tab)
		if os.IsNotExist(err) {
			continue
		}
		if err != nil || tab.Device == phone || tab.Target == phone {
			return false
		}
	}
	return true
}

type teamRow struct {
	Device  string `json:"device"`
	Alias   string `json:"alias"`
	Role    string `json:"role"`
	Offline bool   `json:"offline"`
}
type teamFile struct {
	Schema   int       `json:"schema"`
	Verified string    `json:"verified_at"`
	Checked  string    `json:"checked_at"`
	Status   string    `json:"status"`
	Rows     []teamRow `json:"rows"`
}
type teamCache struct {
	mu   sync.Mutex
	good teamFile
}

// Reject unknown, case-variant, duplicate, null or missing keys before
// decoding typed fields. Never serialize the input or file errors directly.
func teamObject(data []byte, fields map[string]any) bool {
	d := json.NewDecoder(bytes.NewReader(data))
	t, err := d.Token()
	if err != nil || t != json.Delim('{') {
		return false
	}
	for d.More() {
		k, err := d.Token()
		name, ok := k.(string)
		dest := fields[name]
		if err != nil || !ok || dest == nil {
			return false
		}
		var v json.RawMessage
		if d.Decode(&v) != nil || bytes.Equal(v, []byte("null")) || json.Unmarshal(v, dest) != nil {
			return false
		}
		delete(fields, name)
	}
	t, err = d.Token()
	if err != nil || t != json.Delim('}') || len(fields) != 0 {
		return false
	}
	_, err = d.Token()
	return err == io.EOF
}

var teamForbidden = regexp.MustCompile(`(?i)[\p{C}\p{Zl}\p{Zp}�<>【】\[\]{}@/\\|＃#／＼＠]|://|[a-z]:|[a-z0-9-]+\.[a-z]{2,}|[a-f0-9]{16}|[0-9]{8}|[a-f0-9]{8}-[a-f0-9]{4}-|(?:ou|oc|om|cli|sk|work|chat)[_-][a-z0-9]{6}`)

func teamText(v string, limit int) bool {
	return v != "" && strings.TrimSpace(v) == v && utf8.RuneCountInString(v) <= limit && !teamForbidden.MatchString(v)
}
func teamTime(raw string) (time.Time, bool) {
	t, err := time.Parse(time.RFC3339, raw)
	return t, err == nil && (raw == t.UTC().Format(time.RFC3339) || raw == t.UTC().Format("2006-01-02T15:04:05+00:00"))
}
func teamRead(dir string, now time.Time) (teamFile, bool) {
	const maxSize = 512 << 10
	var x teamFile
	p := filepath.Join(dir, "team-shared.json")
	info, err := os.Lstat(p)
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxSize || info.Size() < 2 {
		return x, false
	}
	f, err := os.Open(p)
	if err != nil {
		return x, false
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !os.SameFile(st, info) || !singleTeamFile(f, st) {
		return x, false
	}
	data, err := io.ReadAll(io.LimitReader(f, maxSize+1))
	if err != nil || int64(len(data)) != info.Size() || !utf8.Valid(data) {
		return x, false
	}
	var rows []json.RawMessage
	if !teamObject(data, map[string]any{"schema": &x.Schema, "verified_at": &x.Verified, "checked_at": &x.Checked, "status": &x.Status, "rows": &rows}) || x.Schema != 1 || len(rows) > 300 {
		return x, false
	}
	v, vok := teamTime(x.Verified)
	c, cok := teamTime(x.Checked)
	if !vok || !cok || v.After(c) || c.After(now) || (x.Status != "ok" && x.Status != "review" && x.Status != "offline") {
		return x, false
	}
	x.Verified = v.Format(time.RFC3339)
	x.Checked = c.Format(time.RFC3339)
	x.Rows = make([]teamRow, 0, len(rows))
	for _, raw := range rows {
		var r teamRow
		if !teamObject(raw, map[string]any{"device": &r.Device, "alias": &r.Alias, "role": &r.Role, "offline": &r.Offline}) ||
			(r.Device != "work" && r.Device != "personal") || !teamText(r.Alias, 48) || !teamText(r.Role, 160) {
			return x, false
		}
		x.Rows = append(x.Rows, r)
	}
	return x, true
}

func (cache *teamCache) load(dir string, now time.Time) teamFile {
	cache.mu.Lock()
	defer cache.mu.Unlock()
	value, ok := teamRead(dir, now)
	prev := cache.good
	if ok && value.Checked >= prev.Checked && value.Verified >= prev.Verified &&
		(value.Status == "ok" || len(value.Rows) > 0 || len(prev.Rows) == 0) {
		cache.good = value
	} else {
		value = prev
		value.Status = "review"
	}
	if value.Schema == 0 {
		return teamFile{Schema: 1, Status: "review", Rows: []teamRow{}}
	}
	checked, _ := teamTime(value.Checked)
	verified, _ := teamTime(value.Verified)
	if checked.After(now) || now.Sub(checked) >= 36*time.Hour || now.Sub(verified) >= 30*24*time.Hour {
		value.Status = "offline"
	}
	return value
}
