//go:build ts_omit_health

package main

// Without the library's connection tracking the node could never say "connected" or "lost" (approval.go, stateOf), so
// a build with this tag fails here. The README has the right command.
var _ = build_without_the_tag_ts_omit_health
