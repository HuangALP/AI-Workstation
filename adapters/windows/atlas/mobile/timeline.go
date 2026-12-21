package main

import (
	"encoding/json"
	"regexp"
	"sort"
	"strings"
)

// The input types are deliberately separate from the wire format.
type localTask struct {
	Owner, Status, Milestone, Title, Action, Result string
	Evidence                                        string
	FollowKind                                      *string
	FollowMissing                                   bool
	FollowAlias                                     string // only to suppress accidental mentions in local source text
	Incomplete                                      bool
	Changes                                         []json.RawMessage
}
type localLink struct {
	Origin, Target, Sender, Receiver, State string
	At                                      int64
}
type localSession struct {
	ID, Agent string
	Events    []json.RawMessage
}
type event struct {
	at         int64
	kind, text string
}
type indexed struct {
	Agent  string
	Events []event
}
type step struct {
	Group, Title, Owner, Status, Note, Next string
	Follow, Proof                           string
	Missing                                 bool
	History                                 []entry
}
type entry struct {
	At              int64
	Who, Kind, Text string
}

var unsafeText = regexp.MustCompile("(?i)redacted|https?:|www[.]|[\\\\/<>@=]|[A-Za-z0-9_-]{24,}|[0-9]{8,}|[0-9]+[.][0-9]+[.][0-9]+[.][0-9]+|password|bearer|cookie|api.?key|token|secret|tskey|ghp_|sk-|密钥|验证码|口令|密码|配对码|令牌|凭据|提示词原文|命令行|powershell|cmd[.]exe|BEGIN PRIVATE")

func caption(raw, fallback string, limit int) string {
	v := strings.TrimSpace(raw)
	if v == "" || v == "—" || v == "-" || strings.ContainsAny(v, "\r\n\t【】／＼") || unsafeText.MatchString(v) {
		return fallback
	}
	r := []rune(v)
	if len(r) > limit {
		return string(r[:limit]) + "…"
	}
	return v
}
func agent(a string) bool   { return a == "Codex" || a == "DeepSeek" || a == "Antigravity" }
func ownerOK(s string) bool { return agent(s) || s == "用户" || s == "待分配" }

var statusLabel = map[string]string{"accepted": "已验收", "active": "进行中", "blocked": "受阻", "review": "待验收", "todo": "待办"}

func recorded(v string) bool {
	switch strings.TrimSpace(v) {
	case "", "-", "—", "待补", "待查", "无", "N/A":
		return false
	}
	return true
}

// Evidence may itself be a path or contain a private session name. Emit only
// a fixed category and presence, never any part of the source.
func proofSummary(raw string) string {
	if !recorded(raw) {
		return "未登记依据"
	}
	for _, label := range []string{"截图", "报告", "样稿", "测试记录", "清单", "日志"} {
		if strings.Contains(raw, label) {
			return "已登记" + label
		}
	}
	return "已登记依据"
}

func follow(t localTask, owner, status string, missing bool) string {
	if status == "accepted" {
		return ""
	}
	// An explicitly empty classification must not be reinterpreted locally.
	if t.FollowKind != nil {
		switch *t.FollowKind {
		case "accept":
			if missing {
				return "check"
			}
			return "accept"
		case "decision", "blocked", "check", "":
			return *t.FollowKind
		default:
			return "check"
		}
	}
	if owner == "用户" {
		if status == "review" {
			if missing {
				return "check"
			}
			return "accept"
		}
		return "decision"
	}
	switch status {
	case "blocked":
		return "blocked"
	case "review":
		return "check"
	}
	return ""
}

func makeStep(t localTask, owner, status string) step {
	s := step{Owner: owner, Status: status, Group: caption(t.Milestone, "项目步骤", 36), Title: "未命名步骤"}
	s.Missing = t.FollowMissing || t.Incomplete || !recorded(t.Evidence) || !recorded(t.Result)
	s.Follow = follow(t, owner, status, s.Missing)
	// Named, manually maintained board rows only. Never include evidence paths.
	if t.Milestone != "" {
		s.Title = caption(t.Title, "任务摘要已隐藏", 52)
		s.Proof = proofSummary(t.Evidence)
		if recorded(t.Result) {
			s.Note = caption(t.Result, "结果请在电脑端查看", 78)
		}
		if status != "accepted" {
			s.Next = caption(t.Action, "", 60)
		}
	}
	if t.Incomplete && s.Note == "" {
		s.Note = "缺少验收依据或结果"
	}
	for _, raw := range t.Changes {
		var v []any
		if json.Unmarshal(raw, &v) != nil || len(v) != 5 {
			continue
		}
		at, _ := v[0].(float64)
		a, _ := v[1].(string)
		u, _ := v[2].(string)
		b, _ := v[3].(string)
		w, _ := v[4].(string)
		if at <= 0 || at > 1e14 || !ownerOK(a) || !ownerOK(b) || statusLabel[u] == "" || statusLabel[w] == "" || a == b && u == w {
			continue
		}
		who := b
		if a != b {
			who = a + " → " + b
		}
		text := statusLabel[u] + " → " + statusLabel[w]
		if u == w {
			text = "负责人调整 · " + statusLabel[w]
		}
		s.History = append(s.History, entry{int64(at), who, "任务变化", text})
	}
	s.History = recent(s.History, 12)
	return s
}
func recent(items []entry, n int) []entry {
	sort.SliceStable(items, func(i, j int) bool { return items[i].At > items[j].At })
	if len(items) > n {
		return items[:n]
	}
	return items
}
func sessionIndex(list []localSession) map[string]indexed {
	result := make(map[string]indexed)
	for _, s := range list {
		if !agent(s.Agent) || s.ID == "" {
			continue
		}
		x := indexed{Agent: s.Agent}
		for _, raw := range s.Events {
			var tuple []json.RawMessage
			var e event
			if json.Unmarshal(raw, &tuple) != nil || len(tuple) != 3 || json.Unmarshal(tuple[0], &e.at) != nil || e.at <= 0 || json.Unmarshal(tuple[1], &e.kind) != nil {
				continue
			}
			switch e.kind {
			case "request", "answer":
				if json.Unmarshal(tuple[2], &e.text) != nil {
					continue
				}
			case "file", "handoff", "error", "tool":
			default:
				continue
			}
			x.Events = append(x.Events, e)
		}
		sort.SliceStable(x.Events, func(i, j int) bool { return x.Events[i].at < x.Events[j].at })
		result[s.ID] = x
	}
	return result
}

// Only a fixed label may leave this classifier. A sender topic is context,
// not a quote or proof of what a recipient was asked to do.
var topics = []struct {
	label string
	keys  []string
}{
	{"协作梗概与任务时间线", []string{"时间线", "timeline", "协作梗概", "交互的梗概"}},
	{"看板白屏与加载提速", []string{"白屏", "一片白", "增量刷新", "加载慢", "数据压缩"}},
	{"平板接入与配对", []string{"ipad", "平板"}},
	{"手机代理与私网接入", []string{"shadowrocket", "tailscale", "手机配对"}},
	{"项目自动登记与进度跟踪", []string{"自动登记", "自动跟踪", "项目进度"}},
	{"工具盘点与更新", []string{"工具盘点", "工具筛查", "工具清理", "工具升级", "工具周检"}},
	{"多助手协作与任务分工", []string{"harness-dispatch", "分工", "多助手", "协作规则"}},
	{"项目管理与看板", []string{"项目管理", "atlas", "看板"}},
	{"模型版本与评估", []string{"模型更新", "模型版本", "模型周检", "模型评估"}},
	{"设备部署与迁移", []string{"换机", "部署", "新电脑"}},
	{"技能安装与规则配置", []string{"技能", "skill", "协作偏好"}},
	{"访问权限与审批", []string{"交互审批", "审批", "权限", "approval"}},
	{"助手间通信测试", []string{"六向", "communication", "通信", "互通", "通讯", "双向"}},
	{"工具调用测试", []string{"mcp", "shell", "tool call", "playwright", "工具实测"}},
	{"方案评审与风险检查", []string{"交叉审阅", "独立复核", "审查", "review", "反例", "风险"}},
}

func topic(text string) string {
	lower := strings.ToLower(text)
	for _, t := range topics {
		for _, k := range t.keys {
			if strings.Contains(lower, k) {
				return t.label
			}
		}
	}
	return ""
}
func exchanges(links []localLink, ss map[string]indexed) []entry {
	items := []entry{}
	for _, l := range links {
		if !agent(l.Origin) || !agent(l.Target) || l.Origin == l.Target || l.At <= 0 {
			continue
		}
		kind := map[string]string{"Verified": "通信自检", "Blocked": "调用受阻", "Attempt": "接手未确认", "Returned": "调用已返回"}[l.State]
		if kind == "" {
			continue
		}
		label := ""
		if l.State == "Verified" {
			label = "已核对通信回执"
		} else {
			if dst, ok := ss[l.Receiver]; ok && dst.Agent == l.Target {
				for _, e := range dst.Events {
					if e.kind == "request" && e.at <= l.At && l.At-e.at <= 300000 {
						if tag := topic(e.text); tag != "" {
							label = "请求主题 · " + tag
							break
						}
					}
				}
			}
			if src, ok := ss[l.Sender]; label == "" && ok && src.Agent == l.Origin {
				for n := len(src.Events) - 1; n >= 0; n-- {
					e := src.Events[n]
					if e.at > l.At {
						continue
					}
					if l.At-e.at > 1800000 || e.kind == "answer" {
						break
					}
					if e.kind == "request" {
						if tag := topic(e.text); tag != "" {
							label = "发起方上下文 · " + tag
						}
						break
					}
				}
			}
		}
		if label == "" {
			label = "仅有调用记录，主题未确认"
		}
		items = append(items, entry{l.At, l.Origin + " → " + l.Target, kind, label})
	}
	return recent(items, 50)
}

// Milestones from an explicitly mapped session. Do not treat file events as
// successful writes, later replies as resolution or quiet time as failure.
func turns(x indexed) []entry {
	var items []entry
	tag := ""
	wrote := false
	for _, e := range x.Events {
		switch e.kind {
		case "request":
			tag = topic(e.text)
			wrote = false
			if tag != "" {
				items = append(items, entry{e.at, x.Agent, "收到任务", tag})
			}
		case "file":
			if tag != "" && !wrote {
				items = append(items, entry{e.at, x.Agent, "文件操作", tag})
				wrote = true
			}
		case "answer":
			if tag != "" {
				items = append(items, entry{e.at, x.Agent, "已有回复", tag})
				tag = ""
			}
		}
	}
	return recent(items, 12)
}
