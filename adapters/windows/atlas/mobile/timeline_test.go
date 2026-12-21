package main

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestFollowSummary(t *testing.T) {
	for _, tc := range []struct {
		owner, status, kind, want string
		missing                   bool
	}{
		{"用户", "review", "legacy", "accept", false},
		{"用户", "review", "legacy", "check", true},
		{"用户", "blocked", "legacy", "decision", false},
		{"Codex", "blocked", "legacy", "blocked", false},
		{"Codex", "review", "legacy", "check", false},
		{"Codex", "active", "legacy", "", false},
		{"用户", "accepted", "decision", "", false},
		{"Codex", "review", "", "", false},
		{"Codex", "review", "accept", "check", true},
		{"Codex", "review", "accept", "accept", false},
		{"Codex", "blocked", "decision", "decision", false},
		{"用户", "review", "DO_NOT_SHOW", "check", false},
	} {
		task := localTask{Milestone: "阶段", Evidence: "截图", Result: "样稿就绪", FollowMissing: tc.missing}
		if tc.kind != "legacy" {
			task.FollowKind = &tc.kind
		}
		item := makeStep(task, tc.owner, tc.status)
		if item.Follow != tc.want || item.Missing != tc.missing {
			t.Fatalf("%+v => %+v", tc, item)
		}
	}
	for _, v := range []string{"", "—", "待补", "待查", "无", "N/A"} {
		task := localTask{Milestone: "阶段", Evidence: v, Result: "样稿就绪"}
		item := makeStep(task, "用户", "review")
		if !item.Missing || item.Follow != "check" || item.Proof != "未登记依据" {
			t.Fatal(item)
		}
	}
}

func TestFollowPrivacy(t *testing.T) {
	source := strings.Replace(fakeBoard, "复核交接", "核对 ＮＥＶＥＲ＿ＳＨＯＷ", 1)
	source = strings.Replace(source, "检查手机显示", "查看 never_show", 1)
	source = strings.Replace(source, "建议按阶段归纳", "反馈给 NEVER_SHOW", 1)
	source = strings.Replace(source, "Demo Alpha", "【NEVER_SHOW】", 1)
	source = strings.Replace(source, `"evidence":"NEVER_SHOW"`, `"followAlias":"NEVER_SHOW","followKind":"check","evidence":"C:\\NEVER_SHOW\\截图.png"`, 1)
	p, err := summarize([]byte(source))
	if err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(p)
	for _, token := range []string{"NEVER_SHOW", "never_show", "ＮＥＶＥＲ", "followAlias", ".png", "C:", digest("NEVER_SHOW")} {
		if strings.Contains(string(raw), token) {
			t.Fatal("private data in brief", token)
		}
	}
	if p.Projects[digest("project1")].Steps[0].Proof != "已登记截图" {
		t.Fatal("missing fixed evidence category")
	}
	base, err := summarize([]byte(fakeBoard))
	if err != nil {
		t.Fatal(err)
	}
	newAlias, err := summarize([]byte(strings.Replace(fakeBoard, `"evidence"`, `"followAlias":"NOT_A_CONTACT","evidence"`, 1)))
	if err != nil || newAlias.Version != base.Version {
		t.Fatal("alias-only change altered version")
	}
}

func TestHandoffPrivacy(t *testing.T) {
	sample := map[string]indexed{
		"src": {"Codex", []event{{10, "request", "NEVER_SHOW 白屏"}}},
		"dst": {"DeepSeek", []event{{12, "request", "NEVER_SHOW 时间线"}, {14, "answer", "NEVER_SHOW 已完成"}}},
	}
	links := []localLink{
		{"Codex", "DeepSeek", "src", "dst", "Returned", 15},
		{"Codex", "DeepSeek", "src", "", "Attempt", 16},
		{"Codex", "Antigravity", "src", "dst", "Blocked", 17},
		{"Codex", "Antigravity", "src", "", "Verified", 18},
		{"Codex", "Antigravity", "src", "", "Returned", 5000000},
		{"Other", "Antigravity", "src", "", "Returned", 5000000},
	}
	result := exchanges(links, sample)
	if len(result) != 5 || result[0].Text != "仅有调用记录，主题未确认" || result[1].Kind != "通信自检" || result[2].Kind != "调用受阻" || result[3].Kind != "接手未确认" || !strings.Contains(result[4].Text, "任务时间线") {
		t.Fatal(result)
	}
	if strings.Contains(result[2].Text, "任务时间线") {
		t.Fatal("unrelated receiver")
	}
	raw, _ := json.Marshal(result)
	if strings.Contains(string(raw), "NEVER_SHOW") || strings.Contains(string(raw), "已完成") {
		t.Fatal("raw text leak")
	}
	for _, v := range []string{"tskey-auth-test", "http://test", "C:/data", "user@example.test", "密码 abc", "ghp_fake", "配对码 1234567890", "<script>"} {
		if caption(v, "", 24) != "" {
			t.Fatal("unsafe caption")
		}
	}
	p, err := summarize([]byte(fakeBoard))
	if err != nil {
		t.Fatal(err)
	}
	proj := p.Projects[digest("project1")]
	if len(proj.Log) != 2 || len(proj.Steps) != 2 || len(proj.Steps[0].History) != 1 || len(proj.Steps[1].History) != 0 {
		t.Fatal("tree or history missing")
	}
	var c versionCache
	c.delta(p, "")
	newer, _ := summarize([]byte(strings.Replace(fakeBoard, "建议按阶段归纳", "更新方案", 1)))
	delta := c.delta(newer, p.Version)
	if delta.Talks != nil || len(delta.Projects) != 1 {
		t.Fatal("unchanged talks sent")
	}
	clean, _ := summarize([]byte(strings.Replace(fakeBoard, "Attempt", "Undefined", 1)))
	cleared := c.delta(clean, p.Version)
	if cleared.Talks == nil || len(cleared.Talks) != 0 {
		t.Fatal("stale handoff state")
	}
}
