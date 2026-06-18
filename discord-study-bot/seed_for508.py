"""
Seed the study-bot SQLite database with SANS FOR508 exam questions.

Run from the discord-study-bot directory:
    python seed_for508.py
"""

import asyncio

import database as db

# ---------------------------------------------------------------------------
# Topic + card definitions
# ---------------------------------------------------------------------------

TOPICS = [
    {
        "name": "Memory Forensics",
        "description": (
            "Volatility framework, process analysis, memory acquisition, "
            "and memory-based malware detection"
        ),
        "cards": [
            {
                "question": "What is the difference between the Volatility `pslist` and `psscan` plugins?",
                "answer": (
                    "`pslist` walks the EPROCESS doubly-linked list — a rootkit can hide a process "
                    "by unlinking it (DKOM). `psscan` scans raw memory for EPROCESS pool tags, so it "
                    "finds hidden/terminated processes that `pslist` misses."
                ),
            },
            {
                "question": "What does the Volatility `malfind` plugin detect?",
                "answer": (
                    "Memory regions that are executable, not backed by a file on disk, and contain "
                    "suspicious characteristics like PE headers — typically indicating code injection "
                    "or reflective DLL loading."
                ),
            },
            {
                "question": "What is process hollowing (Process Doppelgänging)?",
                "answer": (
                    "The attacker creates a legitimate process in suspended state, unmaps its memory, "
                    "writes malicious code into that address space, then resumes execution — the process "
                    "appears legitimate in the process list but runs malicious code."
                ),
            },
            {
                "question": (
                    "What Volatility plugin would you use to detect a DKOM "
                    "(Direct Kernel Object Manipulation) attack hiding a process?"
                ),
                "answer": (
                    "`psscan` (pool tag scanning) or `psxview` which cross-references multiple process "
                    "listing methods to identify discrepancies indicating hidden processes."
                ),
            },
            {
                "question": (
                    "What does the `netscan` Volatility plugin reveal, and how does it differ "
                    "from `connections`/`connscan`?"
                ),
                "answer": (
                    "`netscan` works on Vista+ and reveals active and recently closed TCP/UDP connections "
                    "and listening sockets by scanning for network structure pool tags. "
                    "`connections`/`connscan` are for Windows XP/2003 only."
                ),
            },
            {
                "question": (
                    "Where in memory would you look to find a process's loaded DLLs "
                    "and environment variables?"
                ),
                "answer": (
                    "The PEB (Process Environment Block) — specifically the `Ldr` field which contains "
                    "three linked lists of loaded modules. Volatility's `dlllist` plugin parses this. "
                    "Environment variables are also in the PEB at `ProcessParameters`."
                ),
            },
            {
                "question": (
                    "What is a process's VAD (Virtual Address Descriptor) tree, "
                    "and why is it forensically significant?"
                ),
                "answer": (
                    "The VAD tree tracks virtual memory allocations for a process. Analysts look for VAD "
                    "entries marked PAGE_EXECUTE_READWRITE that have no mapped file backing — a strong "
                    "indicator of injected shellcode."
                ),
            },
            {
                "question": "What Volatility plugin dumps a specific process's memory to disk for further analysis?",
                "answer": (
                    "`memdump` dumps all addressable memory for a process. `procdump` reconstructs the PE "
                    "executable from memory. Use `procdump` to extract an injected DLL; use `memdump` for "
                    "full process memory."
                ),
            },
            {
                "question": "What artifact in memory indicates a process used reflective DLL injection?",
                "answer": (
                    "A PE header (MZ/`4D5A`) found in a memory region that is executable, read-write, and "
                    "has no associated file on disk in the VAD tree — `malfind` will flag this. The DLL "
                    "loads itself without going through the Windows loader."
                ),
            },
            {
                "question": (
                    "What is the significance of the `_EPROCESS` kernel structure "
                    "in Windows memory forensics?"
                ),
                "answer": (
                    "It is the kernel's representation of a running process. It contains the process name, "
                    "PID, PPID, token (privileges), handle table, VAD root, and the ActiveProcessLinks that "
                    "`pslist` walks. Manipulating it is how rootkits hide processes."
                ),
            },
            {
                "question": "How would you extract the command line of a running process from a memory image?",
                "answer": (
                    "Use Volatility's `cmdline` or `dlllist` plugin — both read the PEB's "
                    "`ProcessParameters` structure which stores the full command line string used to "
                    "launch the process."
                ),
            },
            {
                "question": "What does the Volatility `shimcache` / `shimcachemem` plugin retrieve?",
                "answer": (
                    "Application Compatibility Cache (ShimCache) entries cached in memory in the kernel — "
                    "useful because it may contain more recent entries than what has been flushed to the "
                    "registry on disk."
                ),
            },
        ],
    },
    {
        "name": "Windows Artifact Analysis",
        "description": (
            "Registry hives, prefetch, ShimCache, Amcache, UserAssist, "
            "Shellbags, LNK files, and Jump Lists"
        ),
        "cards": [
            {
                "question": "What is the ShimCache (AppCompatCache) and where is it stored?",
                "answer": (
                    "The Application Compatibility Cache records executables that have run or been present "
                    "on the system (file path, last modified time, file size on older OSes). Stored in "
                    "registry: `HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\AppCompatCache`. "
                    "Key forensic value: proves a file existed on disk even if deleted."
                ),
            },
            {
                "question": "What does Amcache.hve record that ShimCache does not?",
                "answer": (
                    "Amcache (`C:\\Windows\\AppCompat\\Programs\\Amcache.hve`) records SHA1 hash of the "
                    "executable, full path, publisher, install date, and last execution time. ShimCache "
                    "only records path and timestamps. Amcache's SHA1 can confirm the exact binary even "
                    "after deletion."
                ),
            },
            {
                "question": "What is the UserAssist registry key and what does it track?",
                "answer": (
                    "Located at `HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\UserAssist`, "
                    "it tracks GUI applications launched from Windows Explorer (Start Menu, Desktop). "
                    "Entries are ROT13 encoded and include run count and last execution timestamp."
                ),
            },
            {
                "question": "What are Shellbags and why are they important in forensics?",
                "answer": (
                    "Shellbags are registry artifacts in `NTUSER.DAT` "
                    "(`Software\\Microsoft\\Windows\\Shell\\BagMRU`) that record folder access and view "
                    "preferences — including folders on network shares, USB drives, and zip files. They "
                    "prove a user navigated to a location even if the folder no longer exists."
                ),
            },
            {
                "question": "What information does a Windows LNK (shortcut) file contain?",
                "answer": (
                    "Target file path, creation/modification/access timestamps of the *target*, file size, "
                    "volume serial number, NetBIOS hostname of the source machine, and MAC address. "
                    "Critically, LNK files created automatically (recent items) can reveal files opened "
                    "from removable media even after the drive is removed."
                ),
            },
            {
                "question": "Where are automatic Jump List files stored, and what do they reveal?",
                "answer": (
                    "`%APPDATA%\\Microsoft\\Windows\\Recent\\AutomaticDestinations\\` — they record files "
                    "recently opened by each application (keyed by AppID). They reveal recently opened "
                    "files, their full paths, and timestamps — evidence that persists even after the "
                    "files are deleted."
                ),
            },
            {
                "question": "What is the Prefetch file, what does it contain, and where is it stored?",
                "answer": (
                    "Windows creates a `.pf` file in `C:\\Windows\\Prefetch` the first time an executable "
                    "runs. It contains the executable name, run count, last 8 run timestamps (Win8+), and "
                    "a list of files/directories loaded during the first 10 seconds of execution. Key "
                    "evidence of program execution."
                ),
            },
            {
                "question": "What registry key tracks recently accessed files (MRU lists) in Windows?",
                "answer": (
                    "`HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\RecentDocs` tracks "
                    "recently opened files by extension. `OpenSavePidlMRU` and `LastVisitedPidlMRU` track "
                    "Open/Save dialog usage. These survive file deletion."
                ),
            },
            {
                "question": (
                    "What Windows artifact would you examine to determine if a USB device "
                    "was ever connected to a system?"
                ),
                "answer": (
                    "`HKLM\\SYSTEM\\CurrentControlSet\\Enum\\USBSTOR` — lists all USB storage devices ever "
                    "connected, including device type, serial number, and timestamps. Cross-reference with "
                    "`HKLM\\SOFTWARE\\Microsoft\\Windows Portable Devices` for drive letters and user "
                    "associations."
                ),
            },
            {
                "question": "What is the BAM (Background Activity Moderator) and why is it forensically valuable?",
                "answer": (
                    "`HKLM\\SYSTEM\\CurrentControlSet\\Services\\bam\\State\\UserSettings\\{SID}` — "
                    "introduced in Windows 10 1709, it records last execution time for programs in the "
                    "background. Survives reboots. Valuable because it provides execution timestamps for "
                    "files that may have been deleted."
                ),
            },
            {
                "question": "What does the Windows `RunMRU` registry key record?",
                "answer": (
                    "`HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\RunMRU` records "
                    "commands typed into the Run dialog (Win+R). It can reveal attacker-typed commands "
                    "like `cmd.exe`, PowerShell invocations, or UNC paths to malicious payloads."
                ),
            },
            {
                "question": "What is the TypedPaths registry artifact?",
                "answer": (
                    "`HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\TypedPaths` records "
                    "paths manually typed into the Windows Explorer address bar. Can reveal attacker "
                    "access to network shares, USB paths, or specific directories."
                ),
            },
        ],
    },
    {
        "name": "NTFS & Disk Forensics",
        "description": (
            "MFT, NTFS metadata, timestamps, ADS, USN Journal, and file system analysis"
        ),
        "cards": [
            {
                "question": (
                    "What are the four NTFS timestamps tracked in both $STANDARD_INFORMATION "
                    "and $FILE_NAME, and what does MACE stand for?"
                ),
                "answer": (
                    "MACE = Modified (file content last changed), Accessed (last read), Changed ($MFT "
                    "entry last modified — also called \"MFT Modified\"), Entry Modified. Both attributes "
                    "store all four, but $FILE_NAME is harder to modify with standard tools."
                ),
            },
            {
                "question": "What is timestomping and how can it be detected?",
                "answer": (
                    "Timestomping is the manipulation of $STANDARD_INFORMATION timestamps to make a "
                    "malicious file appear older or match other files. Detected by comparing "
                    "$STANDARD_INFORMATION timestamps against $FILE_NAME timestamps — legitimate files "
                    "normally have matching (or close) timestamps; a discrepancy (especially SI earlier "
                    "than FN) indicates tampering."
                ),
            },
            {
                "question": "What is the $MFT and what information does each record contain?",
                "answer": (
                    "The Master File Table is the heart of NTFS — every file and directory has at least "
                    "one 1KB MFT record containing attributes: $STANDARD_INFORMATION (timestamps, flags), "
                    "$FILE_NAME (name, parent, timestamps), $DATA (file content or pointer to data runs), "
                    "and $OBJECT_ID. Deleted file records remain until the space is reused."
                ),
            },
            {
                "question": "What is the $UsnJrnl ($J stream) and how is it used in forensics?",
                "answer": (
                    "The Update Sequence Number Journal is an NTFS change log recording every file system "
                    "change: creation, deletion, rename, attribute change. Located in "
                    "`$Extend\\$UsnJrnl:$J`. Even if a file is deleted, the journal may contain its "
                    "history. Parsed with tools like MFTECmd or analyzeMFT."
                ),
            },
            {
                "question": "What is the $LogFile in NTFS?",
                "answer": (
                    "A circular transaction log used by NTFS for crash recovery. Stores redo/undo records "
                    "for recent file system operations. Forensically useful for recovering recently deleted "
                    "MFT records or detecting anti-forensic wiping that missed the log."
                ),
            },
            {
                "question": "What are Alternate Data Streams (ADS) and how do attackers abuse them?",
                "answer": (
                    "NTFS allows multiple data streams per file named `filename.ext:streamname`. Attackers "
                    "use ADS to hide malicious executables or data inside innocent files (e.g., "
                    "`legit.txt:evil.exe`). The `dir /r` command or forensic tools reveal ADS. Windows "
                    "also uses `Zone.Identifier` ADS to mark downloaded files."
                ),
            },
            {
                "question": "What is the Zone.Identifier ADS and what does it indicate?",
                "answer": (
                    "When a file is downloaded via a browser or email client, Windows attaches a "
                    "`Zone.Identifier` stream marking the file's zone of origin (3 = Internet). This "
                    "\"Mark of the Web\" (MOTW) triggers SmartScreen and UAC warnings. Its *absence* on a "
                    "file that should have it may indicate manual copying or anti-forensic stripping."
                ),
            },
            {
                "question": "What is file system slack space and what types exist?",
                "answer": (
                    "File slack = unused space within the last cluster of a file (between EOF and end of "
                    "cluster). Drive slack / RAM slack = remnants of previous data. Volume slack = space "
                    "between last partition and end of disk. File slack can contain remnants of previously "
                    "stored data."
                ),
            },
            {
                "question": "What does the MFT sequence number tell a forensic analyst?",
                "answer": (
                    "The sequence number increments each time an MFT entry is reused for a new file. If a "
                    "file reference (in an LNK, shellbag, or directory entry) points to an MFT entry "
                    "whose sequence number has changed, the original file was deleted and a new file "
                    "reused that slot."
                ),
            },
            {
                "question": "How does a forensic analyst recover deleted files from NTFS?",
                "answer": (
                    "1) Parse MFT for entries with the \"not in use\" flag set — the $FILE_NAME and data "
                    "run information may still be intact. 2) Carve the $DATA attribute if the entry is "
                    "still available. 3) Check the $UsnJrnl for deletion events. 4) Carve unallocated "
                    "clusters using file signatures (header/footer carving)."
                ),
            },
            {
                "question": "What is the $I30 index in NTFS and why is it forensically valuable?",
                "answer": (
                    "`$I30` is the index attribute in directory MFT records containing the B-tree of "
                    "directory entries. When files are deleted from a directory, their entries may persist "
                    "in slack space within the `$I30` index — revealing file names and timestamps of "
                    "files that are no longer present."
                ),
            },
        ],
    },
    {
        "name": "Windows Event Log Forensics",
        "description": (
            "Security, System, and Application event log analysis, "
            "key Event IDs, and logon types"
        ),
        "cards": [
            {
                "question": "What Event ID indicates a successful account logon, and in which log?",
                "answer": (
                    "Event ID 4624 in the Security log. It records the account name, logon type, source IP "
                    "(for network logons), authentication package, and workstation name."
                ),
            },
            {
                "question": "What are the key differences between logon types 2, 3, 10, and 5?",
                "answer": (
                    "Type 2 = Interactive (local keyboard logon). Type 3 = Network (SMB, net use — "
                    "credentials sent over network, no credential caching). Type 10 = RemoteInteractive "
                    "(RDP session). Type 5 = Service (a service account starting a service). Type 3 leaves "
                    "no credential cache; Type 10 does cache credentials on the target."
                ),
            },
            {
                "question": "What Event ID indicates a new service was installed, and in which log?",
                "answer": (
                    "Event ID 7045 in the System log. Critical for detecting PsExec (installs PSEXESVC), "
                    "malware persistence via services, and lateral movement. Contains service name, file "
                    "path, and account it runs under."
                ),
            },
            {
                "question": (
                    "What Event ID records process creation, and what must be enabled to see it?"
                ),
                "answer": (
                    "Event ID 4688 in the Security log. Requires \"Audit Process Creation\" audit policy. "
                    "With command-line auditing enabled (via Group Policy), it also logs the full command "
                    "line — critical for detecting PowerShell, cmd.exe abuse, and LOLBin usage."
                ),
            },
            {
                "question": (
                    "What Event IDs are associated with PowerShell logging, and what do they record?"
                ),
                "answer": (
                    "4103 = Module logging (pipeline execution). 4104 = Script Block Logging (full script "
                    "content, even obfuscated code is logged after decode). 400/403 in "
                    "Microsoft-Windows-PowerShell/Operational = engine lifecycle. Script block logging is "
                    "the most valuable — logs the actual code executed."
                ),
            },
            {
                "question": "What Event ID indicates a scheduled task was created, and where?",
                "answer": (
                    "Event ID 4698 (Security log) for task creation. Event ID 106 in "
                    "Microsoft-Windows-TaskScheduler/Operational. Task details including name, action, and "
                    "trigger are logged. Used to detect persistence mechanisms."
                ),
            },
            {
                "question": "What Event IDs would you look for to detect a Pass-the-Hash attack?",
                "answer": (
                    "4624 with Logon Type 3 and Authentication Package = NTLM (not Kerberos), especially "
                    "from an unusual source IP or at an unusual time. Combined with 4776 (NTLM credential "
                    "validation). Kerberos logons (type 3) would show 4768/4769 instead."
                ),
            },
            {
                "question": "What Event ID tracks changes to local group membership?",
                "answer": (
                    "4732 = member added to a security-enabled local group. 4728 = member added to a "
                    "global group. 4756 = member added to universal group. Combined with 4720 (account "
                    "creation) and 4726 (account deletion)."
                ),
            },
            {
                "question": "What does Event ID 1102 in the Security log indicate?",
                "answer": (
                    "The Security audit log was cleared — a strong indicator of attacker anti-forensics. "
                    "The event records who cleared the log. Corresponds to Event ID 104 in the System log "
                    "(System log cleared)."
                ),
            },
            {
                "question": "What Event IDs indicate RDP (Remote Desktop) activity?",
                "answer": (
                    "Security log: 4624 Type 10 (successful RDP logon), 4634/4647 (logoff). "
                    "Microsoft-Windows-TerminalServices-RemoteConnectionManager/Operational: 1149 "
                    "(successful RDP auth, includes source IP). "
                    "Microsoft-Windows-TerminalServices-LocalSessionManager/Operational: 21 (session "
                    "logon), 24 (session disconnect), 25 (session reconnect)."
                ),
            },
            {
                "question": (
                    "What Event ID in the Security log indicates Kerberos ticket requests, "
                    "and what's the forensic value?"
                ),
                "answer": (
                    "4768 = Kerberos TGT request (shows account and client IP). 4769 = Kerberos service "
                    "ticket request (shows which service was accessed). Anomalous 4769 events (RC4 "
                    "encryption when AES expected, or tickets requested for services the user shouldn't "
                    "access) can indicate Kerberoasting."
                ),
            },
            {
                "question": "What is the forensic significance of Event ID 4776?",
                "answer": (
                    "NTLM credential validation event on the authenticating domain controller. Logs the "
                    "account name and source workstation. Failed attempts (error code 0xC000006A = wrong "
                    "password, 0xC0000064 = no such user) indicate password spraying or brute force. "
                    "Successful NTLM auth when Kerberos is expected may indicate Pass-the-Hash."
                ),
            },
        ],
    },
    {
        "name": "Threat Hunting",
        "description": (
            "Hunting methodologies, MITRE ATT&CK, IOCs vs TTPs, LOLBins, "
            "and hunting hypotheses"
        ),
        "cards": [
            {
                "question": "What is the difference between an IOC and a TTP?",
                "answer": (
                    "IOC (Indicator of Compromise) = specific, atomic evidence of a known threat: file "
                    "hash, IP address, domain, registry key. Brittle — easily changed by attackers. TTP "
                    "(Tactic, Technique, Procedure) = *how* an attacker operates: their methods, tools, "
                    "patterns. TTPs are much more stable and useful for hunting because attackers rarely "
                    "change their fundamental methods."
                ),
            },
            {
                "question": "What is the MITRE ATT&CK framework and how is it used in threat hunting?",
                "answer": (
                    "ATT&CK is a knowledge base of adversary tactics and techniques based on real-world "
                    "observations, organized by the kill chain phase (Initial Access → Execution → "
                    "Persistence → etc.). Threat hunters use it to build hypotheses (\"adversary may be "
                    "using T1055 Process Injection\"), map detections to coverage gaps, and document "
                    "findings."
                ),
            },
            {
                "question": (
                    "What does \"living off the land\" (LotL) mean in the context of threat hunting?"
                ),
                "answer": (
                    "Attackers use legitimate, built-in OS tools (LOLBins/LOLScripts) to execute malicious "
                    "actions — avoiding custom malware that triggers AV. Common examples: `certutil` for "
                    "download, `mshta` for execution, `regsvr32` for proxy execution, `wmic` for lateral "
                    "movement, `bitsadmin` for download. Hard to detect because the tools are legitimate."
                ),
            },
            {
                "question": "Name five common LOLBins and how attackers abuse them.",
                "answer": (
                    "1) `certutil.exe` — decode base64 payloads, download files (certutil -urlcache). "
                    "2) `mshta.exe` — execute HTA files/inline VBScript/JScript from URLs. "
                    "3) `regsvr32.exe` (Squiblydoo) — proxy-execute COM scriptlets from URLs bypassing "
                    "AppLocker. "
                    "4) `rundll32.exe` — execute DLL exports or JavaScript via mshtml.dll. "
                    "5) `bitsadmin.exe` / BITS — persistent background file downloads/uploads."
                ),
            },
            {
                "question": "What is a hunting hypothesis and how do you form one?",
                "answer": (
                    "A testable assumption about adversary presence, derived from: threat intel (known "
                    "actor TTPs), ATT&CK techniques, environmental anomalies, or past incidents. "
                    "Structure: \"I believe [adversary action] is occurring because [evidence/intel], "
                    "which would be visible as [observable artifact/data source].\" Drives data collection "
                    "and analysis rather than waiting for alerts."
                ),
            },
            {
                "question": "What is the Pyramid of Pain and why does it matter for threat hunting?",
                "answer": (
                    "David Bianco's model ranking IOC types by how much pain it causes adversaries if you "
                    "detect/block them. Bottom (easy to change): hash values, IP addresses, domain names. "
                    "Middle: network/host artifacts. Top (hard to change): tools, TTPs. Hunting at the "
                    "TTP level is far more resilient — forces attackers to change fundamental behavior."
                ),
            },
            {
                "question": (
                    "What is beaconing and how would you hunt for C2 beaconing in network logs?"
                ),
                "answer": (
                    "Regular, periodic outbound connections to a C2 server — malware \"checking in\" for "
                    "commands. Hunting: look for connections with consistent intervals (jitter analysis), "
                    "long-duration connections with low data transfer, connections to rare/new external "
                    "IPs/domains, use of unusual ports for HTTP(S). Statistical analysis (stacking "
                    "connection intervals) reveals low-and-slow beaconing."
                ),
            },
            {
                "question": "What is stack counting (frequency analysis) in threat hunting?",
                "answer": (
                    "Aggregate a field across your environment and look at the outliers — processes, "
                    "parent-child relationships, domains, registry keys. Rare occurrences stand out. "
                    "Example: stack `ParentProcess → ChildProcess` pairs across all endpoints — most will "
                    "be normal (explorer→chrome); rare pairs (Word→cmd.exe) are suspicious. Relies on "
                    "\"attacker activity is rare in most environments.\""
                ),
            },
            {
                "question": (
                    "What is a parent-child process anomaly and give three suspicious examples?"
                ),
                "answer": (
                    "Unexpected process spawning another process that doesn't occur in normal operations. "
                    "Examples: 1) `winword.exe` or `excel.exe` spawning `cmd.exe`, `powershell.exe`, or "
                    "`wscript.exe` (macro execution). 2) `svchost.exe` spawning `cmd.exe` (possible "
                    "service exploitation). 3) `mshta.exe` spawning `powershell.exe` (HTA-based payload). "
                    "Browser processes spawning non-browser child processes is also suspicious."
                ),
            },
            {
                "question": "What is Kerberoasting and how do you hunt for it?",
                "answer": (
                    "Attackers request Kerberos service tickets (TGS) for service accounts with SPNs, then "
                    "crack the RC4-encrypted tickets offline. Hunt: look for Event ID 4769 with Ticket "
                    "Encryption Type 0x17 (RC4-HMAC) — normal modern environments use AES. A user "
                    "requesting many TGS tickets in a short time for varied SPNs is a strong signal."
                ),
            },
            {
                "question": "What is AS-REP Roasting and how does it differ from Kerberoasting?",
                "answer": (
                    "AS-REP Roasting targets accounts with \"Do not require Kerberos pre-authentication\" "
                    "set. Attacker requests AS-REP for that account without needing credentials — the KDC "
                    "returns an AS-REP encrypted with the user's password hash which can be cracked "
                    "offline. Hunt: Event ID 4768 with pre-authentication type 0 (no pre-auth)."
                ),
            },
        ],
    },
    {
        "name": "Incident Response",
        "description": (
            "IR lifecycle, triage methodology, order of volatility, and DFIR fundamentals"
        ),
        "cards": [
            {
                "question": "What are the six phases of the PICERL incident response lifecycle?",
                "answer": (
                    "1) Preparation — policies, tools, training, playbooks. "
                    "2) Identification — detect and confirm the incident. "
                    "3) Containment — limit damage (short-term: isolate; long-term: patch). "
                    "4) Eradication — remove malware, close access. "
                    "5) Recovery — restore systems, monitor for re-infection. "
                    "6) Lessons Learned — document, improve."
                ),
            },
            {
                "question": (
                    "What is the order of volatility in digital forensics, and why does it matter?"
                ),
                "answer": (
                    "Collect most volatile to least: 1) CPU registers, cache. 2) RAM (running processes, "
                    "network connections, encryption keys). 3) Network state (routing tables, ARP cache). "
                    "4) Running processes. 5) Disk (persistent storage). 6) Remote logging/monitoring. "
                    "7) Physical configuration. 8) Archival media. Matters because volatile data is lost "
                    "on shutdown — always capture memory before pulling power."
                ),
            },
            {
                "question": "What is the difference between live response and dead-box forensics?",
                "answer": (
                    "Live response = system is running — you capture volatile data (RAM, running processes, "
                    "network connections, logged-on users) before shutdown. Enables recovery of encryption "
                    "keys, injected code, and network connections. Dead-box = system is powered off — you "
                    "image the disk. Safer (no risk of malware reacting), but volatile data is lost."
                ),
            },
            {
                "question": "What is triage in DFIR and what artifacts are typically collected?",
                "answer": (
                    "Rapid targeted collection of the most forensically significant artifacts — faster than "
                    "full disk imaging. Typical triage collection: running processes, network connections, "
                    "registry hives (SYSTEM, SOFTWARE, NTUSER.DAT), event logs, prefetch, "
                    "Amcache/ShimCache, $MFT, scheduled tasks, services, autoruns, and a memory image. "
                    "Tools: KAPE, CyLR, Velociraptor."
                ),
            },
            {
                "question": "What is KAPE and how is it used in incident response?",
                "answer": (
                    "Kroll Artifact Parser and Extractor — a triage tool that collects forensic artifacts "
                    "from live systems or mounted images using \"Targets\" (what to collect) and "
                    "\"Modules\" (how to process them). Targets define file/registry paths; Modules run "
                    "parsers (like MFTECmd, RECmd). Enables rapid, consistent artifact collection across "
                    "many endpoints."
                ),
            },
            {
                "question": "What is a forensic image and what hashing is performed?",
                "answer": (
                    "A bit-for-bit copy of a storage device (E01, dd/raw format). MD5 and/or "
                    "SHA1/SHA256 hashes are calculated before and after imaging to verify integrity — any "
                    "change to the image invalidates it. The write blocker prevents any writes to the "
                    "evidence drive during acquisition."
                ),
            },
            {
                "question": "What is Velociraptor and how does it support enterprise IR?",
                "answer": (
                    "An open-source endpoint monitoring and DFIR platform. Deploys agents across an "
                    "enterprise; analysts write VQL (Velociraptor Query Language) to hunt for artifacts, "
                    "collect evidence, and respond at scale — thousands of endpoints simultaneously. "
                    "Useful for hunting for a specific IOC or artifact across an entire fleet."
                ),
            },
            {
                "question": (
                    "What is the difference between containment strategies: isolation vs. monitoring?"
                ),
                "answer": (
                    "Isolation = immediately cut the compromised host from the network — stops lateral "
                    "movement and data exfiltration but alerts the attacker. Monitoring = leave the system "
                    "running while collecting additional intelligence (observe C2, find more implants, "
                    "identify full scope). Choice depends on: business impact, IR phase, and whether you "
                    "have enough evidence to act."
                ),
            },
            {
                "question": (
                    "What is the significance of the \"dwell time\" metric in incident response?"
                ),
                "answer": (
                    "Dwell time = the period between initial compromise and detection. Industry average is "
                    "weeks to months. Long dwell time means the attacker has had more time for "
                    "reconnaissance, lateral movement, data staging, and exfiltration. Reducing detection "
                    "time (through better monitoring and hunting) limits the blast radius."
                ),
            },
        ],
    },
    {
        "name": "Lateral Movement & Persistence",
        "description": (
            "Pass-the-Hash, Pass-the-Ticket, Golden/Silver Tickets, common persistence "
            "mechanisms, and detection artifacts"
        ),
        "cards": [
            {
                "question": "What is Pass-the-Hash (PtH) and what artifacts does it leave?",
                "answer": (
                    "An attacker captures an NTLM hash (from memory via mimikatz, from SAM/NTDS.dit) and "
                    "uses it to authenticate to services without knowing the plaintext password. NTLM "
                    "authentication doesn't require the cleartext password. Artifacts: Event ID 4624 "
                    "Type 3 with NTLM authentication package, EventID 4776 on domain controller, no "
                    "Type 2/10 logon preceding it."
                ),
            },
            {
                "question": "What is Pass-the-Ticket (PtT) and how does it differ from PtH?",
                "answer": (
                    "PtT steals a valid Kerberos TGT or service ticket from memory (using tools like "
                    "mimikatz `sekurlsa::tickets`) and injects it into another session. No password or "
                    "hash needed — valid Kerberos ticket grants access until it expires. Artifacts: Event "
                    "ID 4768/4769 from unexpected source IPs, tickets used from systems where the user "
                    "isn't logged in."
                ),
            },
            {
                "question": "What is a Golden Ticket attack?",
                "answer": (
                    "Attacker compromises the KRBTGT account hash (from the domain controller's "
                    "NTDS.dit). Using this, they forge a TGT for any user with any group memberships, "
                    "valid for an arbitrary duration. Highly persistent — survives password changes of "
                    "regular accounts. Mitigation: reset KRBTGT password twice. Detection: ticket "
                    "lifetime exceeds domain policy, tickets for non-existent accounts, EventID 4769 "
                    "with unusual encryption."
                ),
            },
            {
                "question": "What is a Silver Ticket attack?",
                "answer": (
                    "Forging a Kerberos service ticket (TGS) using a service account's hash — no "
                    "interaction with the DC needed. Grants access to that specific service only. Harder "
                    "to detect than Golden Ticket because no DC contact occurs. Detection: Event ID 4627 "
                    "on the service host, absence of corresponding 4768/4769 on the DC for a valid "
                    "service ticket."
                ),
            },
            {
                "question": "What artifacts does PsExec leave on the target system?",
                "answer": (
                    "1) PSEXESVC.exe copied to `C:\\Windows\\`. "
                    "2) EventID 7045 (System) — PSEXESVC service installed. "
                    "3) EventID 4624 Type 3 logon. "
                    "4) Prefetch entry for PSEXESVC.exe. "
                    "5) Named pipe `\\\\.\\pipe\\psexesvc`. "
                    "6) Registry service entry under "
                    "`HKLM\\SYSTEM\\CurrentControlSet\\Services\\PSEXESVC`."
                ),
            },
            {
                "question": "What are the most common persistence mechanisms attackers use on Windows?",
                "answer": (
                    "1) Registry Run keys (`HKLM/HKCU\\...\\Run`). "
                    "2) Scheduled Tasks. "
                    "3) Services. "
                    "4) DLL hijacking / DLL search order hijacking. "
                    "5) COM object hijacking. "
                    "6) Startup folder (`shell:startup`). "
                    "7) Boot/Logon scripts. "
                    "8) WMI event subscriptions. "
                    "9) Image File Execution Options (IFEO) debugger key. "
                    "10) AppInit_DLLs. Tools: Autoruns by Sysinternals to enumerate all."
                ),
            },
            {
                "question": (
                    "What is WMI event subscription persistence and how is it detected?"
                ),
                "answer": (
                    "Attacker creates a WMI permanent event subscription: EventFilter (trigger condition) "
                    "+ EventConsumer (action, e.g., run process) + FilterToConsumerBinding. Survives "
                    "reboots, runs as SYSTEM, not visible in Autoruns by default. Detection: "
                    "`Get-WMIObject -Namespace root\\subscription -Class "
                    "__EventFilter/Consumer/Binding`, or Velociraptor/KAPE collection of WMI repository "
                    "(`%SystemRoot%\\System32\\wbem\\Repository`)."
                ),
            },
            {
                "question": (
                    "What Windows event logs contain evidence of lateral movement via remote services?"
                ),
                "answer": (
                    "On the *target* system: Security 4624 (Type 3 network logon), Security 4672 (special "
                    "privilege logon if admin), System 7045 (service creation), System 7036 (service "
                    "state change). On the *source* system: no specific event for outbound SMB. Combined "
                    "with named pipe activity and file access to `ADMIN$` / `IPC$` shares."
                ),
            },
            {
                "question": "What is LSASS and why do attackers target it?",
                "answer": (
                    "Local Security Authority Subsystem Service (`lsass.exe`) manages authentication on "
                    "Windows. It holds credential material in memory: NTLM hashes, Kerberos tickets, and "
                    "sometimes cleartext passwords (via WDigest). Tools like mimikatz dump LSASS memory "
                    "to extract credentials. Detection: EventID 10 (Sysmon — LSASS memory access), "
                    "anomalous processes opening LSASS with PROCESS_VM_READ access."
                ),
            },
            {
                "question": "What is DCSync and how does it work?",
                "answer": (
                    "DCSync uses the MS-DRSR protocol (Directory Replication Service) to request password "
                    "hashes from a Domain Controller as if the attacker's machine were another DC — no "
                    "code runs on the DC itself. Requires Replicating Directory Changes permissions. "
                    "Artifacts: Event IDs 4662 on the DC (directory service access with replication "
                    "GUIDs), network traffic on port 135/RPC. Mimikatz command: `lsadump::dcsync`."
                ),
            },
        ],
    },
    {
        "name": "Anti-Forensics Detection",
        "description": (
            "Timestomping, log clearing, evidence destruction techniques, "
            "and how to detect them"
        ),
        "cards": [
            {
                "question": (
                    "How is timestomping detected even after $STANDARD_INFORMATION "
                    "timestamps are modified?"
                ),
                "answer": (
                    "Compare $STANDARD_INFORMATION (easily modified by tools like timestomp) against "
                    "$FILE_NAME timestamps (require kernel-level access to change — most tools don't). "
                    "If SI timestamps predate FN timestamps, or if SI timestamps are suspiciously round "
                    "numbers, stomping is likely. Also: if SI timestamps predate the OS install date or "
                    "the file's own creation date in $FN, it's anomalous."
                ),
            },
            {
                "question": "What evidence of log clearing would you look for?",
                "answer": (
                    "Event ID 1102 (Security log cleared) and 104 (System log cleared) — these are "
                    "generated even when the log is cleared. The clearing event includes who cleared it. "
                    "Also: gaps in event IDs or timestamps in logs, missing logs entirely, or the "
                    "presence of specialized clearing tools (wevtutil, ClearEventLog API calls in "
                    "Sysmon 13)."
                ),
            },
            {
                "question": (
                    "What is the Windows Volume Shadow Copy Service (VSS) and how does it help forensics?"
                ),
                "answer": (
                    "VSS creates point-in-time snapshots of volumes. Even if an attacker deletes files or "
                    "modifies logs, previous VSS snapshots may contain the originals. Analysts can mount "
                    "shadow copies to access prior versions. Ransomware often deletes shadow copies "
                    "(`vssadmin delete shadows`) — detect via Event ID 524 or process command line "
                    "logging."
                ),
            },
            {
                "question": "What is Secure Delete / file wiping and can it be detected?",
                "answer": (
                    "Tools like SDelete overwrite file content before deleting — defeating file carving. "
                    "However: the MFT record remains (showing the file existed), the $UsnJrnl records "
                    "the file activity, prefetch/ShimCache may record execution of wiping tools, and "
                    "$LogFile may contain fragments. Zero-filled clusters in unallocated space can "
                    "indicate wiping."
                ),
            },
            {
                "question": (
                    "What does the presence of tools like mimikatz, PsExec, or Cobalt Strike on a system "
                    "tell you even if they were deleted?"
                ),
                "answer": (
                    "Prefetch files record execution and loaded files. ShimCache/Amcache record file "
                    "presence and execution. The $UsnJrnl records creation and deletion. Event logs "
                    "(4688) may record the process launch. Memory forensics may find remnants if the "
                    "system hasn't been rebooted. File carving may recover the binaries from unallocated "
                    "space."
                ),
            },
        ],
    },
]


# ---------------------------------------------------------------------------
# Main seeding coroutine
# ---------------------------------------------------------------------------


async def main() -> None:
    print("Initialising database...")
    await db.init_db()
    print("Database ready.\n")

    total_topics_added = 0
    total_cards_added = 0

    for topic_def in TOPICS:
        name = topic_def["name"]
        description = topic_def["description"]
        cards = topic_def["cards"]

        print(f"Adding topic: {name}...")

        # Try to insert the topic; skip silently if it already exists.
        topic_id: int | None = None
        try:
            topic_id = await db.add_topic(name, description)
            total_topics_added += 1
        except ValueError:
            print(f"  (Topic '{name}' already exists — skipping topic insert)")
            row = await db.get_topic_by_name(name)
            if row is None:
                print(f"  ERROR: Could not retrieve existing topic '{name}'. Skipping cards.")
                continue
            topic_id = row["id"]

        # Add all cards for this topic.
        cards_added = 0
        for card in cards:
            await db.add_card(topic_id, card["question"], card["answer"])
            cards_added += 1

        total_cards_added += cards_added
        print(f"  Added {cards_added} cards to {name}")

    print()
    print("=" * 50)
    print(f"Seeding complete.")
    print(f"  Topics added : {total_topics_added}")
    print(f"  Cards added  : {total_cards_added}")
    print("=" * 50)


if __name__ == "__main__":
    asyncio.run(main())
