package main

// Native Windows helpers. Everything here used to be done by starting hidden
// PowerShell, cmd or rundll32 processes — the kind of behaviour antivirus
// tools treat as suspicious in an unsigned program. These do the same jobs
// with ordinary Windows API calls instead.

import (
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"unsafe"
)

var (
	advapi32                   = syscall.NewLazyDLL("advapi32.dll")
	pRegCreateKeyExW           = advapi32.NewProc("RegCreateKeyExW")
	pRegSetValueExW            = advapi32.NewProc("RegSetValueExW")
	pRegCloseKey               = advapi32.NewProc("RegCloseKey")
	pRegDeleteTreeW            = advapi32.NewProc("RegDeleteTreeW")
	pShellExecuteW             = shell32.NewProc("ShellExecuteW")
	pSHChangeNotify            = shell32.NewProc("SHChangeNotify")
	pSHBrowseForFolderW        = shell32.NewProc("SHBrowseForFolderW")
	pSHGetPathFromIDListW      = shell32.NewProc("SHGetPathFromIDListW")
	pCoTaskMemFree             = ole32.NewProc("CoTaskMemFree")
	pCoUninitialize            = ole32.NewProc("CoUninitialize")
	pOpenClipboard             = user32.NewProc("OpenClipboard")
	pCloseClipboard            = user32.NewProc("CloseClipboard")
	pGetClipboardData          = user32.NewProc("GetClipboardData")
	pIsClipboardFormatAvail    = user32.NewProc("IsClipboardFormatAvailable")
	pRegisterClipboardFormatW  = user32.NewProc("RegisterClipboardFormatW")
	pGlobalLock                = kernel32.NewProc("GlobalLock")
	pGlobalUnlock              = kernel32.NewProc("GlobalUnlock")
	pGlobalSize                = kernel32.NewProc("GlobalSize")
	pOpenProcess               = kernel32.NewProc("OpenProcess")
	pTerminateProcess          = kernel32.NewProc("TerminateProcess")
	pQueryFullProcessImageName = kernel32.NewProc("QueryFullProcessImageNameW")

	clsidShellLink   = guid{0x00021401, 0x0000, 0x0000, [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidIShellLinkW   = guid{0x000214F9, 0x0000, 0x0000, [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	iidIPersistFile  = guid{0x0000010B, 0x0000, 0x0000, [8]byte{0xC0, 0, 0, 0, 0, 0, 0, 0x46}}
	uninstallRegPath = `Software\Microsoft\Windows\CurrentVersion\Uninstall\SinTax`
)

const (
	hkcu          = 0x80000001
	keyWrite      = 0x20006
	regSZ         = 1
	regDWORD      = 4
	coinitSTA     = 0x2
	swShowNormal  = 1
	cfDIB         = 8
	procTerminate = 0x0001
	procQueryInfo = 0x1000
)

// onComThread runs fn on a dedicated OS thread set up for COM (shell dialogs and shortcuts need this).
func onComThread(fn func()) {
	done := make(chan struct{})
	go func() {
		runtime.LockOSThread()
		defer runtime.UnlockOSThread()
		pCoInitializeEx.Call(0, coinitSTA)
		defer pCoUninitialize.Call()
		fn()
		close(done)
	}()
	<-done
}

// openURL opens a web address or Windows URI in the default handler.
func openURL(u string) error {
	r, _, _ := pShellExecuteW.Call(0, uintptr(unsafe.Pointer(u16("open"))), uintptr(unsafe.Pointer(u16(u))), 0, 0, swShowNormal)
	if r <= 32 {
		return errors.New("couldn't open " + u)
	}
	return nil
}

// ---------- shortcuts ----------

func createShortcut(lnk, target, args, workDir, icon, desc string) error {
	var err error
	onComThread(func() {
		var sl uintptr
		if r, _, _ := pCoCreateInstance.Call(uintptr(unsafe.Pointer(&clsidShellLink)), 0, 1 /*CLSCTX_INPROC_SERVER*/, uintptr(unsafe.Pointer(&iidIShellLinkW)), uintptr(unsafe.Pointer(&sl))); r != 0 || sl == 0 {
			err = errors.New("couldn't create the shortcut")
			return
		}
		defer comRelease(sl)
		comCall(sl, 20, uintptr(unsafe.Pointer(u16(target))))  // SetPath
		comCall(sl, 11, uintptr(unsafe.Pointer(u16(args))))    // SetArguments
		comCall(sl, 9, uintptr(unsafe.Pointer(u16(workDir))))  // SetWorkingDirectory
		comCall(sl, 7, uintptr(unsafe.Pointer(u16(desc))))     // SetDescription
		comCall(sl, 17, uintptr(unsafe.Pointer(u16(icon))), 0) // SetIconLocation
		var pf uintptr
		if r := comCall(sl, 0, uintptr(unsafe.Pointer(&iidIPersistFile)), uintptr(unsafe.Pointer(&pf))); r != 0 || pf == 0 {
			err = errors.New("couldn't save the shortcut")
			return
		}
		defer comRelease(pf)
		if r := comCall(pf, 6, uintptr(unsafe.Pointer(u16(lnk))), 1); r != 0 { // Save
			err = errors.New("couldn't save the shortcut")
		}
	})
	return err
}

func refreshShellIcons() { pSHChangeNotify.Call(0x08000000 /*SHCNE_ASSOCCHANGED*/, 0, 0, 0) }

// ---------- "Apps & features" entry ----------

func regSet(key string, vals map[string]any) error {
	var hk uintptr
	if r, _, _ := pRegCreateKeyExW.Call(hkcu, uintptr(unsafe.Pointer(u16(key))), 0, 0, 0, keyWrite, 0, uintptr(unsafe.Pointer(&hk)), 0); r != 0 {
		return syscall.Errno(r)
	}
	defer pRegCloseKey.Call(hk)
	for name, v := range vals {
		switch x := v.(type) {
		case string:
			s, _ := syscall.UTF16FromString(x)
			pRegSetValueExW.Call(hk, uintptr(unsafe.Pointer(u16(name))), 0, regSZ, uintptr(unsafe.Pointer(&s[0])), uintptr(len(s)*2))
		case uint32:
			pRegSetValueExW.Call(hk, uintptr(unsafe.Pointer(u16(name))), 0, regDWORD, uintptr(unsafe.Pointer(&x)), 4)
		}
	}
	return nil
}

func regDelete(key string) { pRegDeleteTreeW.Call(hkcu, uintptr(unsafe.Pointer(u16(key)))) }

// registerUninstall lists Sin Tax in Settings → Apps like any normal program.
func registerUninstall(exe string) {
	size := uint32(0)
	if st, err := os.Stat(exe); err == nil {
		size = uint32(st.Size() / 1024)
	}
	regSet(uninstallRegPath, map[string]any{
		"DisplayName":     appName,
		"DisplayVersion":  appVersion,
		"Publisher":       "Sin Tax (fan project)",
		"DisplayIcon":     exe + ",0",
		"InstallLocation": filepath.Dir(exe),
		"UninstallString": `"` + exe + `" --uninstall`,
		"Comments":        "Path of Exile 2 price helper",
		"NoModify":        uint32(1),
		"NoRepair":        uint32(1),
		"EstimatedSize":   size,
	})
}

// ---------- processes ----------

type procInfo struct {
	pid, parent uint32
	exe         string
}

func listProcs() []procInfo {
	snap, err := syscall.CreateToolhelp32Snapshot(syscall.TH32CS_SNAPPROCESS, 0)
	if err != nil {
		return nil
	}
	defer syscall.CloseHandle(snap)
	var all []procInfo
	var e syscall.ProcessEntry32
	e.Size = uint32(unsafe.Sizeof(e))
	for err = syscall.Process32First(snap, &e); err == nil; err = syscall.Process32Next(snap, &e) {
		all = append(all, procInfo{e.ProcessID, e.ParentProcessID, strings.ToLower(syscall.UTF16ToString(e.ExeFile[:]))})
	}
	return all
}

func procPath(pid uint32) string {
	h, _, _ := pOpenProcess.Call(procQueryInfo, 0, uintptr(pid))
	if h == 0 {
		return ""
	}
	defer syscall.CloseHandle(syscall.Handle(h))
	buf := make([]uint16, 1024)
	n := uint32(len(buf))
	if r, _, _ := pQueryFullProcessImageName.Call(h, 0, uintptr(unsafe.Pointer(&buf[0])), uintptr(unsafe.Pointer(&n))); r == 0 {
		return ""
	}
	return syscall.UTF16ToString(buf[:n])
}

func endProc(pid uint32) {
	if pid == 0 || pid == uint32(os.Getpid()) {
		return
	}
	if h, _, _ := pOpenProcess.Call(procTerminate, 0, uintptr(pid)); h != 0 {
		pTerminateProcess.Call(h, 0)
		syscall.CloseHandle(syscall.Handle(h))
	}
}

// withChildren adds every child, grandchild… of the given processes.
func withChildren(all []procInfo, set map[uint32]bool) map[uint32]bool {
	for grew := true; grew; {
		grew = false
		for _, p := range all {
			if !set[p.pid] && set[p.parent] {
				set[p.pid], grew = true, true
			}
		}
	}
	return set
}

// ---------- folder / file picker ----------

type browseInfo struct {
	hwndOwner      uintptr
	pidlRoot       uintptr
	pszDisplayName *uint16
	lpszTitle      *uint16
	ulFlags        uint32
	lpfn           uintptr
	lParam         uintptr
	iImage         int32
}

var (
	browseStart string
	browseCB    = syscall.NewCallback(func(hwnd, msg, lp, data uintptr) uintptr {
		if msg == 1 /*BFFM_INITIALIZED*/ && browseStart != "" {
			pSendMessageW.Call(hwnd, 0x467 /*BFFM_SETSELECTIONW*/, 1, uintptr(unsafe.Pointer(u16(browseStart))))
		}
		return 0
	})
	browseMu sync.Mutex
)

// pickFolderOrFile shows Windows' folder picker (log files can be picked too). "" = cancelled.
func pickFolderOrFile(title, start string) string {
	browseMu.Lock()
	defer browseMu.Unlock()
	browseStart = start
	var picked string
	onComThread(func() {
		owner := uintptr(0)
		if w := appWindows(); len(w) > 0 {
			owner = w[0]
		}
		name := make([]uint16, 260)
		bi := browseInfo{hwndOwner: owner, pszDisplayName: &name[0], lpszTitle: u16(title),
			ulFlags: 0x40 | 0x4000 | 0x200 /*NEWDIALOGSTYLE | BROWSEINCLUDEFILES | NONEWFOLDERBUTTON*/, lpfn: browseCB}
		pidl, _, _ := pSHBrowseForFolderW.Call(uintptr(unsafe.Pointer(&bi)))
		if pidl == 0 {
			return
		}
		defer pCoTaskMemFree.Call(pidl)
		buf := make([]uint16, 1024)
		if r, _, _ := pSHGetPathFromIDListW.Call(pidl, uintptr(unsafe.Pointer(&buf[0]))); r != 0 {
			picked = syscall.UTF16ToString(buf)
		}
	})
	return picked
}

// ---------- clipboard picture ----------
