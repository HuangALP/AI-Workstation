package main

import (
	"encoding/json"
	"strings"
	"testing"
)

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
