//go:build !windows

package main

import (
	"os"
	"syscall"
)

func singleTeamFile(_ *os.File, info os.FileInfo) bool {
	st, ok := info.Sys().(*syscall.Stat_t)
	return ok && st.Nlink == 1
}
