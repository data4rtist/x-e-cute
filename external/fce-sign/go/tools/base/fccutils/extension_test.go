package fccutils

import (
	"math/big"
	"strings"
	"testing"

	"github.com/ethereum/go-ethereum/common"
)

func TestEnsureUnusedInstructionsSender(t *testing.T) {
	sender := common.HexToAddress("0x00000000000000000000000000000000000000aa")

	if err := EnsureUnusedInstructionsSender(sender, nil); err != nil {
		t.Fatalf("expected nil for unused sender, got %v", err)
	}

	err := EnsureUnusedInstructionsSender(sender, []*big.Int{big.NewInt(255)})
	if err == nil {
		t.Fatal("expected error for reused sender")
	}
	if !strings.Contains(err.Error(), "Deploy a fresh InstructionSender") {
		t.Fatalf("expected fresh sender guidance, got %v", err)
	}
}

func TestResolveExpectedExtensionID(t *testing.T) {
	sender := common.HexToAddress("0x00000000000000000000000000000000000000bb")

	_, err := ResolveExpectedExtensionID(sender, nil, big.NewInt(0))
	if err == nil || !strings.Contains(err.Error(), "not registered to any extension") {
		t.Fatalf("expected unregistered sender error, got %v", err)
	}

	expected, err := ResolveExpectedExtensionID(sender, []*big.Int{big.NewInt(286)}, big.NewInt(0))
	if err != nil {
		t.Fatalf("expected single binding to succeed, got %v", err)
	}
	if expected.Cmp(big.NewInt(286)) != 0 {
		t.Fatalf("expected extension 286, got %s", expected)
	}

	_, err = ResolveExpectedExtensionID(sender, []*big.Int{big.NewInt(286)}, big.NewInt(255))
	if err == nil || !strings.Contains(err.Error(), "pinned to extension ID 255") {
		t.Fatalf("expected stale sender error, got %v", err)
	}

	_, err = ResolveExpectedExtensionID(sender, []*big.Int{big.NewInt(255), big.NewInt(286)}, big.NewInt(0))
	if err == nil || !strings.Contains(err.Error(), "multiple extension IDs") {
		t.Fatalf("expected multi-binding error, got %v", err)
	}
}
