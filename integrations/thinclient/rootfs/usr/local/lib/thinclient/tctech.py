"""Which lines of a PC's own technical logs may go into a fault report (P198; docs/guides/fault-logs.md).

No Frappe and nothing of ours is imported: the thin client carries this same file, and the server uses it again on what comes.
A line goes only when the WHOLE of it is one of the sentences below, which a driver, the window system or the browser engine writes. Free in a
sentence are numbers and the words of `WORDS` (drivers, plugs, disks, our own programs), nothing else. So there is no place for a name, a title, an
address, a typed word or a key, and a sentence that is not here is left out, however harmless. A new one is added here, on purpose, with a test.
Written with AI assistance (Claude).
"""
import re

LINES_MOST, CHARACTERS_MOST, LOOKED_AT_MOST = 40, 200, 400

WORDS = {
    'N': r'\d{1,9}(?:\.\d{1,9})?',                    # never ten digits in a row: that would be a telephone
    'X': r'(?:0x[0-9a-f]{1,16}|(?=[a-f]{0,7}\d)[0-9a-f]{1,8})',
    'PCI': r'[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.\d',
    'GPU': r'(?:i915|xe|amdgpu|radeon|nouveau|simpledrm|drm)',
    'RING': r'(?:(?:rcs|bcs|vcs|vecs|ccs)\d{1,2}|(?:gfx|comp|sdma|vcn|uvd|vce)[\d._]{0,12})',
    'PLUG': r'(?:HDMI-A|HDMI|DP|eDP|VGA|DVI-I|DVI-D|DVI-A|LVDS|DSI)-\d{1,2}',
    'DISK': r'(?:sd[a-z]\d{0,2}|sr\d|nvme\d(?:n\d(?:p\d{1,2})?)?|mmcblk\d(?:p\d{1,2})?|loop\d{1,3}|dm-\d{1,3})',
    'NIC': r'(?:eth\d|eno\d{1,3}|ens\d{1,3}|enp\d{1,3}s\d{1,3}(?:f\d)?|wlan\d|wlp\d{1,3}s\d{1,3})',
    'NICD': r'(?:r8169|e1000e|igb|igc|ixgbe|tg3|iwlwifi)',
    'PROC': r'(?:chrome|chromium|cage|Xwayland|python3|systemd|systemd-udevd|swapper/\d{1,3}|kswapd\d|kworker/[u\d:]{1,8}|gpu-process)',
    'USB': r'\d{1,2}-\d{1,2}(?:\.\d{1,2}){0,5}',
    'SPEED': r'(?:low-speed|full-speed|high-speed|SuperSpeed|SuperSpeed Plus)',
    'XHCI': r'(?:xhci_hcd|xhci-hcd|ehci-pci)',
    'ERR': r'(?:Device or resource busy|Invalid argument|No such device|Permission denied|Cannot allocate memory|Input/output error|'
           r'No space left on device|Timer expired|Connection timed out|Operation not permitted|Resource temporarily unavailable|Broken pipe)',
    'HEAD': r'\[(?:\d{1,7}:\d{1,7}:)?(?:\d{4}/\d{6}(?:\.\d{1,6})?:)?(?:ERROR|FATAL|WARNING):',
    'GFP': r'(?:(?:GFP_(?:ATOMIC|KERNEL|KERNEL_ACCOUNT|NOWAIT|NOIO|NOFS|USER|DMA|DMA32|HIGHUSER|HIGHUSER_MOVABLE|TRANSHUGE|TRANSHUGE_LIGHT)|'
           r'__GFP_(?:DMA|DMA32|HIGHMEM|MOVABLE|RECLAIMABLE|RECLAIM|DIRECT_RECLAIM|KSWAPD_RECLAIM|HIGH|IO|FS|ZERO|WRITE|NOWARN|RETRY_MAYFAIL|NOFAIL|NORETRY|'
           r'MEMALLOC|NOMEMALLOC|COMP|HARDWALL|THISNODE|ACCOUNT|NOLOCKDEP|ZEROTAGS|SKIP_ZERO|SKIP_KASAN))(?:\|(?=_|G)|(?=\))))+',
    'EGL': r'EGL_(?:NOT_INITIALIZED|CONTEXT_LOST|BAD_(?:ACCESS|ALLOC|ATTRIBUTE|CONFIG|CONTEXT|CURRENT_SURFACE|DISPLAY|MATCH|NATIVE_PIXMAP|NATIVE_WINDOW|PARAMETER|SURFACE))',
    'WLR': r'(?:\d\d:\d\d:\d\d\.\d{3} )?\[(?:ERROR|INFO)\] (?:\[wlr\] )?',
}
SENTENCES = {
    'kernel': (
        r'(?:<GPU> <PCI>: )?(?:<GPU> )?\[drm\] GPU HANG: ecode <N>:<N>:<X>(?:, in <PROC> \[<N>\])?',
        r'<GPU> <PCI>: \[drm\] (?:GT<N>: )?Resetting (?:chip|<RING>) for (?:stopped heartbeat on <RING>|preemption time out|GuC reset|no progress on <RING>)',
        r'<GPU> <PCI>: \[drm\] <PROC>\[<N>\] context reset due to GPU hang',
        r'\[drm:amdgpu_job_timedout(?: \[amdgpu\])?\] \*ERROR\* ring <RING> timeout, (?:signaled seq=<N>, emitted seq=<N>|but soft recovered)',
        r'<GPU> <PCI>: (?:amdgpu: )?GPU (?:reset begin!|reset\(<N>\) succeeded!|reset end with ret = -?<N>|recovery disabled\.)',
        r'<GPU> <PCI>: (?:amdgpu: )?ring <RING> timeout, signaled seq=<N>, emitted seq=<N>',
        r'<GPU> <PCI>: \[drm\] \*ERROR\* (?:\[(?:CRTC|CONNECTOR|PLANE|ENCODER):<N>:(?:pipe [A-D]|<PLUG>)\] )?'
        r'(?:flip_done timed out|commit wait timed out|CPU pipe [A-D] FIFO underrun|failed to retrieve link info, disabling eDP)',
        r'nouveau <PCI>: (?:gr|fifo|disp|DRM): (?:TRAP|fault|channel <N>: killed|SCHED_ERROR <X>)',
        r'INFO: task <PROC>:<N> blocked for more than <N> seconds\.',
        r'(?:watchdog: )?BUG: soft lockup - CPU#<N> stuck for <N>s! \[<PROC>:<N>\]',
        r'watchdog: Watchdog detected hard LOCKUP on cpu <N>',
        r'rcu: INFO: rcu_(?:preempt|sched) (?:detected stalls on CPUs/tasks:|self-detected stall on CPU)',
        r'BUG: (?:kernel NULL pointer dereference, address: <X>|unable to handle page fault for address: <X>)',
        r'(?:Memory cgroup out of memory|Out of memory): Killed process <N> \(<PROC>\)(?: total-vm:<N>kB, anon-rss:<N>kB(?:, file-rss:<N>kB, shmem-rss:<N>kB)?)?'
        r'(?:, UID:<N>)?(?: pgtables:<N>kB)?(?: oom_score_adj:-?<N>)?',
        r'<PROC> invoked oom-killer: gfp_mask=<X>\(<GFP>\), order=<N>, oom_score_adj=-?<N>',
        r'<PROC>: page allocation failure: order:<N>, mode:<X>\(<GFP>\)(?:, nodemask=\(null\))?',
        r'(?:mce: )?CPU<N>: (?:Core|Package) temperature(?: above threshold, cpu clock throttled \(total events = <N>\)|/speed normal)',
        r'mce: \[Hardware Error\]: Machine check events logged',
        r'PM: suspend (?:entry \((?:deep|s2idle)\)|exit)',
        r'(?:I/O error|critical medium error|critical target error), dev <DISK>, sector <N>(?: op <X>:\((?:READ|WRITE)\) flags <X> phys_seg <N> prio class <N>)?',
        r'Buffer I/O error on dev(?:ice)? <DISK>, logical block <N>(?:, (?:async page read|lost async page write))?',
        r'SQUASHFS error: (?:Unable to read (?:page|data cache entry|fragment cache entry|metadata cache entry)(?:, block <X>)?(?:, size <X>)?|'
        r'(?:xz|zlib|zstd|lz4) decompression failed, data probably corrupt|Failed to read block <X>: -<N>)',
        r'ata<N>: (?:SATA link (?:down|up <N> Gbps) \(SStatus <X> SControl <X>\)|failed command: (?:READ|WRITE) FPDMA QUEUED|hard resetting link|'
        r'exception Emask <X> SAct <X> SErr <X> action <X>(?: frozen)?)',
        r'nvme <DISK>: (?:I/O <N> QID <N> timeout, (?:aborting|reset controller)|controller is down; will reset: CSTS=<X>(?:, PCI_STATUS=<X>)?)',
        r'usb <USB>: (?:reset <SPEED> USB device number <N> using <XHCI>|new <SPEED> USB device number <N> using <XHCI>|USB disconnect, device number <N>|'
        r'device descriptor read/(?:64|8|all), error -<N>|device not accepting address <N>, error -<N>)',
        r'xhci_hcd <PCI>: (?:xHCI host controller not responding, assume dead|HC died; cleaning up)',
        r'<NICD> <PCI> <NIC>: (?:Link is (?:Up|Down)|NIC Link is (?:Up|Down)|Detected Hardware Unit Hang|Reset adapter unexpectedly)',
    ),
    'window': (
        r'<WLR>\[(?:backend/drm/(?:atomic|legacy|drm)|render/(?:allocator/gbm|gles2/renderer|swapchain)|types/output/(?:output|swapchain|render))\.c:<N>\] '
        r'(?:connector <PLUG>: )?(?:Atomic (?:commit|test) failed|Failed to page-flip output|Page-flip failed|'
        r'Failed to (?:allocate buffer|commit output|import GBM bo|create GBM device|pick primary buffer format|swap buffers)|'
        r'Swapchain for output <PLUG> failed test|GPU reset|Disconnected|Modesetting with <N>x<N> @ <N> Hz)(?:: <ERR>)?',
        r'<WLR>\[(?:\.\./)?(?:cage|output|seat)\.c:<N>\] (?:Unable to (?:create the wlroots (?:backend|renderer|allocator)|start the backend|commit output)|'
        r'Output <PLUG> (?:added|removed)|Renderer (?:lost|recreated))',
    ),
    'graphics': (
        r'<HEAD>gpu_watchdog_thread\.cc[:(]<N>\)?\] The GPU process hung\. (?:Terminating after <N> ms\.|Restarting after <N> seconds\.)',
        r"<HEAD>gpu_process_host\.cc[:(]<N>\)?\] GPU process (?:exited unexpectedly: exit_code=-?<N>|isn't usable\. Goodbye\.|launch failed: error_code=-?<N>)",
        r'<HEAD>(?:command_buffer_proxy_impl|context_group|context_provider_command_buffer|gles2_cmd_decoder|gl_context_egl|gl_surface_egl|viz_main_impl)\.cc[:(]<N>\)?\] '
        r'(?:GPU state invalid after WaitForGetOffsetInRange\.|ContextResult::k(?:Transient|Fatal)Failure: Failed to send GpuControl\.CreateCommandBuffer\.|'
        r'Context lost during MakeCurrent\.|eglMakeCurrent failed with error <EGL>|Exiting GPU process due to errors during initialization|'
        r'Failed to create shared context for virtualization\.)',
    ),
    'browser': (
        r'<HEAD>(?:browser_child_process_host_impl|child_process_launcher_helper(?:_linux)?|child_process_launcher|zygote_communication_linux|zygote_host_impl_linux)\.cc[:(]<N>\)?\] '
        r'(?:Failed to launch child process|Failed to send GetTerminationStatus message to zygote|(?:Terminating|Killing) child process <N>|write: Broken pipe \(<N>\))',
        r'<HEAD>(?:hang_watcher|memory_pressure_monitor|out_of_memory)\.cc[:(]<N>\)?\] (?:Out of memory\.(?: size=<N>)?|Hang detected\.|Memory pressure level: (?:none|moderate|critical))',
    ),
}


def _form(sentence):
    return re.compile(re.sub(r'<([A-Z]+)>', lambda m: WORDS[m[1]], sentence))


FORMS = {source: [_form(sentence) for sentence in sentences] for source, sentences in SENTENCES.items()}


def clean(source, text):
    """This line as it may go, or None. One that is too long is left out before any form looks at it."""
    if not isinstance(source, str) or source not in FORMS or not isinstance(text, str) or len(text) > LOOKED_AT_MOST:
        return None
    text = text.strip()
    if len(text) > CHARACTERS_MOST or not any(form.fullmatch(text) for form in FORMS[source]):
        return None
    return text
