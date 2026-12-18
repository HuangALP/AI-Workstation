package main

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/big"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"

	"tailscale.com/tsnet"
)

type connection struct {
	State, Login, Address, Name string
	Paired                      bool
	PID                         int
}
type binding struct{ Phone, Code string }
type dashboard struct {
	dir      string
	identify func(*http.Request) string
	mu       sync.Mutex
	next     time.Time
}

func read(p string, v any) error {
	b, err := os.ReadFile(p)
	if err != nil {
		return err
	}
	return json.Unmarshal(b, v)
}
func save(p string, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	t := p + ".new"
	if err = os.WriteFile(t, b, 0600); err != nil {
		return err
	}
	return os.Rename(t, p)
}
func initial(p string) error {
	var b binding
	err := read(p, &b)
	if !errors.Is(err, os.ErrNotExist) {
		return err
	}
	n, err := rand.Int(rand.Reader, big.NewInt(10000000000))
	if err != nil {
		return err
	}
	return save(p, binding{Code: fmt.Sprintf("%010d", n)})
}

var validKey = regexp.MustCompile("^[A-Za-z0-9_-]{32}$")
var client = &http.Client{Timeout: 10 * time.Second, Transport: &http.Transport{DisableCompression: true}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}

func fetch(ctx context.Context, dir, path string) ([]byte, error) {
	var m struct {
		Port int
		Key  string
	}
	bad := errors.New("monitor unavailable")
	if read(filepath.Join(dir, "..", "monitor.json"), &m) != nil || m.Port < 1024 || m.Port > 65535 || !validKey.MatchString(m.Key) {
		return nil, bad
	}
	addr := "http://127.0.0.1:" + strconv.Itoa(m.Port) + "/" + m.Key + path
	req, err := http.NewRequestWithContext(ctx, "GET", addr, nil)
	if err != nil {
		return nil, bad
	}
	res, err := client.Do(req)
	if err != nil {
		return nil, bad
	}
	defer res.Body.Close()
	if res.StatusCode != 200 || res.ContentLength < 0 || res.ContentLength > 32<<20 {
		return nil, bad
	}
	data, err := io.ReadAll(io.LimitReader(res.Body, res.ContentLength))
	if err != nil || int64(len(data)) != res.ContentLength {
		return nil, bad
	}
	return data, nil
}
func (d *dashboard) paired(w http.ResponseWriter, r *http.Request, phone string) bool {
	d.mu.Lock()
	defer d.mu.Unlock()
	p := filepath.Join(d.dir, "pair.json")
	var b binding
	if read(p, &b) != nil {
		http.Error(w, "暂时无法读取配对状态，请稍后重试。", 503)
		return false
	}
	if phone == "" {
		http.Error(w, "无法确认设备身份，请检查 Tailscale 已连接并使用相同账号。", 403)
		return false
	}
	if b.Phone != "" {
		if phone != b.Phone {
			http.Error(w, "此看板已绑定其他设备，请使用已配对的手机。", 403)
			return false
		}
		if r.Method != "GET" {
			showDashboard(w)
			return false
		}
		return true
	}
	if r.Method == "POST" {
		if time.Now().Before(d.next) {
			w.Header().Set("Retry-After", "3")
			http.Error(w, "提交过快，请返回并等待 3 秒再试。", 429)
			return false
		}
		d.next = time.Now().Add(3 * time.Second)
		r.Body = http.MaxBytesReader(w, r.Body, 512)
		if r.ParseForm() != nil || len(b.Code) != 10 || r.PostForm.Get("code") != b.Code {
			http.Error(w, "配对码不正确，请返回并稍后重试。", 403)
			return false
		}
		if save(p, binding{Phone: phone}) != nil {
			http.Error(w, "配对状态保存失败，请稍后再试。", 503)
			return false
		}
		showDashboard(w)
		return false
	}
	if r.URL.Path != "/" {
		http.Error(w, "请先打开看板首页完成配对。", 403)
		return false
	}
	// A no-referrer form can send Origin: null, even when posting to itself.
	w.Header().Set("Referrer-Policy", "same-origin")
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	io.WriteString(w, pairPage)
	return false
}

func showDashboard(w http.ResponseWriter) {
	w.Header().Set("Location", "/")
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.WriteHeader(http.StatusSeeOther)
	io.WriteString(w, `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Atlas</title><p>配对成功。<a href="/">打开实时看板</a></p></html>`)
}

func (d *dashboard) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Cache-Control", "private, no-store")
	h.Set("Content-Disposition", "inline")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
	if !(r.Method == "GET" && (r.RequestURI == "/" || r.RequestURI == "/history") || r.Method == "POST" && r.RequestURI == "/pair") {
		http.Error(w, "此地址无法打开，请返回 Atlas 首页。", 404)
		return
	}
	site := r.Header.Get("Sec-Fetch-Site")
	origin := r.Header.Get("Origin")
	if site != "" && site != "none" && site != "same-origin" || origin != "" && origin != "http://"+r.Host {
		http.Error(w, "无法验证请求来源。请在 Safari 或 Chrome 中重新打开 Atlas 首页，刷新后再试。", 403)
		return
	}
	if !d.paired(w, r, d.identify(r)) {
		return
	}
	data, err := fetch(r.Context(), d.dir, r.URL.Path)
	if err != nil {
		http.Error(w, "Atlas 暂时离线，请稍后刷新。", 503)
		return
	}
	mime := "text/html"
	if r.URL.Path == "/history" {
		mime = "application/json"
	}
	h.Set("Content-Type", mime+"; charset=utf-8")
	w.Write(data)
}
func main() {
	dir, err := os.Executable()
	if err != nil {
		return
	}
	dir = filepath.Dir(dir)
	status := filepath.Join(dir, "connection.json")
	pair := filepath.Join(dir, "pair.json")
	if initial(pair) != nil {
		return
	}
	state := connection{State: "Starting", PID: os.Getpid()}
	save(status, state)
	defer func() { save(status, connection{State: "Stopped"}) }()
	srv := &tsnet.Server{Hostname: "atlas-work", Dir: filepath.Join(dir, "node"), UserLogf: func(string, ...any) {}}
	defer srv.Close()
	ln, err := srv.Listen("tcp", ":80")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		return
	}
	lc, err := srv.LocalClient()
	if err != nil {
		return
	}
	d := &dashboard{dir: dir}
	d.identify = func(r *http.Request) string {
		ctx, cancel := context.WithTimeout(r.Context(), 4*time.Second)
		defer cancel()
		st, err := lc.Status(ctx)
		if err != nil || st.BackendState != "Running" || st.Self == nil || st.Self.UserID == 0 {
			return ""
		}
		host := strings.ToLower(strings.TrimSuffix(r.Host, ":80"))
		dns := strings.TrimSuffix(st.Self.DNSName, ".")
		ok := host != "" && (host == dns || host == strings.Split(dns, ".")[0])
		for _, ip := range st.TailscaleIPs {
			if host == ip.String() {
				ok = true
			}
		}
		if !ok {
			return ""
		}
		wi, err := lc.WhoIs(ctx, r.RemoteAddr)
		if err != nil || wi.Node == nil || wi.Node.IsTagged() || wi.UserProfile == nil || wi.UserProfile.ID != st.Self.UserID || wi.Node.User != st.Self.UserID || wi.Node.StableID == "" {
			return ""
		}
		return fmt.Sprintf("%d/%s", st.Self.UserID, wi.Node.StableID)
	}
	server := http.Server{Handler: d, ReadTimeout: 12 * time.Second, WriteTimeout: 20 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 16384}
	done := make(chan struct{})
	go func() { server.Serve(ln); close(done) }()
	defer server.Close()
	for {
		if _, err := os.Stat(filepath.Join(dir, "enabled")); err != nil {
			return
		}
		ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
		st, err := lc.Status(ctx)
		cancel()
		now := connection{PID: os.Getpid(), State: "Connecting"}
		if err == nil {
			now.State = st.BackendState
			if now.State == "NeedsLogin" && strings.HasPrefix(st.AuthURL, "https://login.tailscale.com/") {
				now.Login = st.AuthURL
			}
			if st.Self != nil && now.State == "Running" {
				now.Name = strings.TrimSuffix(st.Self.DNSName, ".")
				for _, ip := range st.TailscaleIPs {
					if ip.Is4() {
						now.Address = "http://" + ip.String() + "/"
					}
				}
			}
		}
		var b binding
		now.Paired = read(pair, &b) == nil && b.Phone != ""
		if now != state && save(status, now) == nil {
			state = now
		}
		select {
		case <-done:
			return
		case <-time.After(3 * time.Second):
		}
	}
}
