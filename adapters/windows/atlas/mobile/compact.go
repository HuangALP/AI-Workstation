package main

import (
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"
)

//go:embed compact.html
var compactPage []byte

// The monitor stays local. Conversation events are classified locally.
// Auto-tracked project names can be derived from a prompt, so only send
// names attached to registered tasks. Activity never implies acceptance.
type monitorView struct {
	Sessions []localSession
	Links    []localLink
	Board    *struct {
		Projects []struct {
			ID, Name string
			Updated  int64
			Issues   []json.RawMessage
			Tasks    []localTask
			Activity []struct {
				Agent, Signal, Sid string
				At                 int64
			}
		}
		Errors   []json.RawMessage
		Partial  bool
		Scanned  int64
		Timeline string
	}
	Warnings []json.RawMessage
}
type signal struct {
	At    int64
	State string
}
type project struct {
	Name    string
	Updated int64
	Owners  map[string]map[string]int
	Steps   []step
	Log     []entry
}
type brief struct {
	Projects map[string]project
	Agents   map[string]signal
	Partial  bool
	Talks    []entry
}
type packet struct {
	brief
	Version string
	Base    string
	Removed []string
	Scanned int64
}

func digest(v any) string {
	b, _ := json.Marshal(v)
	return fmt.Sprintf("%x", sha256.Sum256(b))[:32]
}

// Suppress directory references even when an editor also pasted them into
// a public-facing caption. No alias or alias-derived lookup key goes on wire.
func nameText(v string) string {
	return strings.ToLower(strings.Map(func(r rune) rune {
		if r >= '！' && r <= '～' {
			return r - '！' + '!'
		}
		return r
	}, strings.Join(strings.Fields(v), "")))
}

func summarize(data []byte) (packet, error) {
	var input monitorView
	var out packet
	if json.Unmarshal(data, &input) != nil || input.Board == nil || input.Board.Projects == nil {
		return out, errors.New("missing board")
	}
	board := input.Board
	private := make(map[string]bool)
	for _, p := range board.Projects {
		for _, t := range p.Tasks {
			if alias := nameText(t.FollowAlias); alias != "" {
				private[alias] = true
			}
		}
	}
	hide := func(v, fallback string) string {
		if v != "" && len(private) > 0 {
			text := nameText(v)
			for alias := range private {
				if strings.Contains(text, alias) {
					return fallback
				}
			}
		}
		return v
	}
	sessions := sessionIndex(input.Sessions)
	out.Talks = exchanges(input.Links, sessions)
	out.Scanned = board.Scanned
	out.Partial = board.Partial || board.Timeline == "paused" || len(input.Warnings) > 0 || len(board.Errors) > 0
	out.Projects = make(map[string]project)
	out.Agents = make(map[string]signal)
	for _, p := range board.Projects {
		for _, a := range p.Activity {
			switch a.Agent {
			case "Codex", "Antigravity", "DeepSeek":
			default:
				continue
			}
			if a.At <= out.Agents[a.Agent].At {
				continue
			}
			switch a.Signal {
			case "Working", "Needs attention", "Reply recorded", "Stopped", "No recent update", "Recent request", "Outcome unclear":
			default:
				a.Signal = "Unknown"
			}
			out.Agents[a.Agent] = signal{a.At, a.Signal}
		}
		// A damaged task table cannot support a trustworthy progress ratio.
		if len(p.Issues) > 0 {
			out.Partial = true
			continue
		}
		if len(p.Tasks) == 0 {
			continue
		}
		key := digest(p.ID)
		if _, exists := out.Projects[key]; p.ID == "" || exists {
			return packet{}, errors.New("invalid project ID")
		}
		row := project{Name: caption(p.Name, "项目", 64), Updated: p.Updated, Owners: make(map[string]map[string]int)}
		row.Name = hide(row.Name, "项目")
		for _, a := range p.Activity {
			if session, ok := sessions[a.Sid]; ok && session.Agent == a.Agent {
				row.Log = append(row.Log, turns(session)...)
			}
		}
		row.Log = recent(row.Log, 16)
		for _, t := range p.Tasks {
			owner := t.Owner
			switch owner {
			case "Codex", "DeepSeek", "Antigravity", "用户", "待分配":
			default:
				owner = "待分配"
				out.Partial = true
			}
			status := t.Status
			switch status {
			case "accepted", "active", "review", "todo", "blocked":
			default:
				status = "unknown"
				out.Partial = true
			}
			if t.Incomplete {
				out.Partial = true
				if status == "accepted" {
					status = "review"
				}
			}
			if row.Owners[owner] == nil {
				row.Owners[owner] = make(map[string]int)
			}
			row.Owners[owner][status]++
			if len(row.Steps) < 80 {
				item := makeStep(t, owner, status)
				item.Group = hide(item.Group, "项目步骤")
				item.Title = hide(item.Title, "任务摘要已隐藏")
				item.Next = hide(item.Next, "")
				item.Note = hide(item.Note, "")
				row.Steps = append(row.Steps, item)
			} else {
				out.Partial = true
			}
		}
		out.Projects[key] = row
	}
	out.Version = digest(out.brief)
	return out, nil
}

// Share only hashes across clients. A missing base (e.g. after restart)
// transparently returns the current summary, never a partial patch.
type versionCache struct {
	sync.Mutex
	order []string
	rows  map[string]map[string]string
}

func (c *versionCache) delta(p packet, base string) packet {
	c.Lock()
	defer c.Unlock()
	if c.rows == nil {
		c.rows = make(map[string]map[string]string)
	}
	previous := c.rows[base]
	current := c.rows[p.Version]
	if current == nil {
		current = make(map[string]string)
		for id, row := range p.Projects {
			current[id] = digest(row)
		}
		current["talks"] = digest(p.Talks)
		c.rows[p.Version] = current
		c.order = append(c.order, p.Version)
		if len(c.order) > 16 {
			delete(c.rows, c.order[0])
			c.order = c.order[1:]
		}
	}
	if previous != nil {
		p.Base = base
		if previous["talks"] == current["talks"] {
			p.Talks = nil
		}
		changed := make(map[string]project)
		for id, row := range p.Projects {
			if previous[id] != current[id] {
				changed[id] = row
			}
		}
		for id := range previous {
			if _, ok := current[id]; !ok {
				p.Removed = append(p.Removed, id)
			}
		}
		p.Projects = changed
	}
	return p
}

func acceptsGzip(value string) bool {
	for _, item := range strings.Split(value, ",") {
		parts := strings.Split(item, ";")
		if !strings.EqualFold(strings.TrimSpace(parts[0]), "gzip") {
			continue
		}
		for _, param := range parts[1:] {
			k, v, ok := strings.Cut(strings.TrimSpace(param), "=")
			if ok && strings.EqualFold(k, "q") {
				q, err := strconv.ParseFloat(strings.TrimSpace(v), 64)
				return err == nil && q > 0 && q <= 1
			}
		}
		return true
	}
	return false
}
func sendBody(w http.ResponseWriter, r *http.Request, b []byte) {
	w.Header().Set("Vary", "Accept-Encoding")
	if len(b) > 256 && acceptsGzip(r.Header.Get("Accept-Encoding")) {
		var dst bytes.Buffer
		z := gzip.NewWriter(&dst)
		z.Write(b)
		if z.Close() == nil && dst.Len() < len(b) {
			b = dst.Bytes()
			w.Header().Set("Content-Encoding", "gzip")
		}
	}
	w.Header().Set("Content-Length", strconv.Itoa(len(b)))
	w.Write(b)
}
func (d *dashboard) compact(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
	defer cancel()
	data, err := fetch(ctx, d.dir, "/history")
	var p packet
	if err == nil {
		p, err = summarize(data)
	}
	home := r.URL.Path == "/"
	payload := []byte("null")
	if err == nil {
		base := ""
		if !home {
			base = r.Header.Get("X-Atlas-Base")
		}
		p = d.versions.delta(p, base)
		w.Header().Set("X-Atlas-Scanned", strconv.FormatInt(p.Scanned, 10))
		if p.Version == base {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		payload, _ = json.Marshal(p) // escapes HTML delimiters before embedding
	} else if !home {
		http.Error(w, "看板暂时不可用", 503)
		return
	}
	if home {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		sendBody(w, r, bytes.Replace(compactPage, []byte("__INITIAL__"), payload, 1))
	} else {
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		sendBody(w, r, payload)
	}
}
