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
	"reflect"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"

	"tailscale.com/ipn/ipnstate"
	"tailscale.com/tsnet"
)

// Override at build time to preserve the host name of an existing node.
var nodeName = "atlas-work"

type connection struct {
	State, Login, Address, Name string
	Paired                      bool
	PID                         int
	Candidates                  []iosCandidate
}
type binding struct{ Phone, Code string }

// Local invitation helper only. A display name never grants access.
type iosCandidate struct{ Name, ID string }

var shadowSlots = [...]string{"shadowrocket.json", "shadowrocket-ipad.json"}

func candidates(st *ipnstate.Status, primary, tablet string, occupied ...string) []iosCandidate {
	var c []iosCandidate
	if st.Self == nil || st.Self.UserID == 0 || primary == "" {
		return c
	}
	for _, peer := range st.Peer {
		if peer == nil || peer.UserID != st.Self.UserID || peer.ID == "" ||
			!strings.EqualFold(peer.OS, "ios") || (peer.Tags != nil && peer.Tags.Len() > 0) {
			continue
		}
		id := fmt.Sprintf("%d/%s", peer.UserID, peer.ID)
		if id == primary || id == tablet || slices.Contains(occupied, id) {
			continue
		}
		name, _, _ := strings.Cut(peer.DNSName, ".")
		if name != "" {
			c = append(c, iosCandidate{name, id})
		}
	}
	slices.SortFunc(c, func(a, b iosCandidate) int { return strings.Compare(a.ID, b.ID) })
	return c
}

// A local invitation is tied to the original phone. Never change pair.json
// when pairing a tablet. Replacing the primary invalidates its extra slot.
type tabletBinding struct {
	Primary, Device, Code string
	Expires               int64
	Target                string `json:",omitempty"` // only for a pending Shadowrocket invite
}
type dashboard struct {
	versions versionCache
	roster   teamCache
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
	if r.RequestURI == "/team" && !teamPhone(d.dir, b, phone) {
		http.Error(w, "仅限已配对的本人手机。", http.StatusForbidden)
		return false
	}
	secondary := b.Phone != "" && phone != b.Phone
	shadow := ""
	var extra tabletBinding
	paired := b.Phone != ""
	code := b.Code
	if secondary {
		p = filepath.Join(d.dir, "tablet.json")
		tabOK := read(p, &extra) == nil && extra.Primary == b.Phone
		if !tabOK || extra.Device != phone {
			for _, slot := range shadowSlots {
				var alt tabletBinding
				path := filepath.Join(d.dir, slot)
				if read(path, &alt) == nil && alt.Primary == b.Phone &&
					(alt.Device == phone || (alt.Device == "" && alt.Target == phone)) {
					p, extra, shadow = path, alt, slot
					break
				}
			}
			if shadow == "" && (!tabOK || extra.Device != "") {
				http.Error(w, "此设备尚未获准查看看板。请在电脑上检查 Atlas 设备配对状态。", 403)
				return false
			}
		}
		paired = extra.Device == phone
		code = extra.Code
		if !paired && (time.Now().Unix() >= extra.Expires || len(code) != 10) {
			if shadow != "" {
				http.Error(w, "Shadowrocket 配对码已过期，请在电脑上重新生成。", 403)
				return false
			}
			http.Error(w, "平板配对码已过期，请在电脑上运行 Pair Tablet.cmd 后重试。", 403)
			return false
		}
	}
	if paired {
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
		if r.ParseForm() != nil || len(code) != 10 || len(r.PostForm["code"]) != 1 || r.PostForm.Get("code") != code {
			http.Error(w, "配对码不正确，请返回并稍后重试。", 403)
			return false
		}
		var result any = binding{Phone: phone}
		if secondary {
			result = tabletBinding{Primary: b.Phone, Device: phone}
		}
		if save(p, result) != nil {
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
	page := pairPage
	if shadow != "" {
		model := "iPhone"
		if shadow == "shadowrocket-ipad.json" {
			model = "iPad"
		}
		page = strings.NewReplacer("手机配对", "Shadowrocket 配对", "配对这部手机", "配对 "+model+" 上的 Shadowrocket", "只有这台 Tailscale 设备能查看实时看板。", "原有配对仍可查看看板。", "自己的手机", "自己的 "+model).Replace(pairPage)
	} else if secondary {
		page = strings.NewReplacer("手机配对", "平板配对", "配对这部手机", "配对这台平板", "只有这台 Tailscale 设备能查看实时看板。", "这台平板和原手机均可查看实时看板。", "自己的手机", "自己的平板").Replace(pairPage)
	}
	sendBody(w, r, []byte(page))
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
	if !(r.Method == "GET" && (r.RequestURI == "/" || r.RequestURI == "/changes" || r.RequestURI == "/team") || r.Method == "POST" && r.RequestURI == "/pair") {
		http.Error(w, "此地址无法打开，请返回 Atlas 首页。", 404)
		return
	}
	site := r.Header.Get("Sec-Fetch-Site")
	origin := r.Header.Get("Origin")
	if site != "" && site != "none" && site != "same-origin" || origin != "" && origin != "http://"+r.Host {
		http.Error(w, "无法验证请求来源。请在 Safari 或 Chrome 中重新打开 Atlas 首页，刷新后再试。", 403)
		return
	}
	if r.RequestURI == "/team" && (r.Header.Get("X-Atlas-Team") != "1" || len(r.Header.Values("X-Atlas-Team")) != 1 || len(r.Header.Values("Origin")) > 1 || len(r.Header.Values("Sec-Fetch-Site")) > 1) {
		http.Error(w, "请从手机看板查看通讯录。", http.StatusForbidden)
		return
	}
	if !d.paired(w, r, d.identify(r)) {
		return
	}
	if r.RequestURI == "/team" {
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_ = json.NewEncoder(w).Encode(d.roster.load(filepath.Dir(d.dir), time.Now()))
		return
	}
	d.compact(w, r)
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
	srv := &tsnet.Server{Hostname: nodeName, Dir: filepath.Join(dir, "node"), UserLogf: func(string, ...any) {}}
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
		if now.Paired && now.State == "Running" {
			var tab tabletBinding
			if read(filepath.Join(dir, "tablet.json"), &tab) == nil && tab.Primary == b.Phone && tab.Device != "" {
				var occupied []string
				for _, slot := range shadowSlots {
					var alt tabletBinding
					if read(filepath.Join(dir, slot), &alt) == nil && alt.Primary == b.Phone && alt.Device != "" {
						occupied = append(occupied, alt.Device)
					}
				}
				now.Candidates = candidates(st, b.Phone, tab.Device, occupied...)
			}
		}
		if !reflect.DeepEqual(now, state) && save(status, now) == nil {
			state = now
		}
		select {
		case <-done:
			return
		case <-time.After(3 * time.Second):
		}
	}
}
