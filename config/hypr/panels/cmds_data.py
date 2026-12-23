"""Terminal command reference -- the content behind cmds.py.

Deliberately *this* machine's commands, not a generic Linux list: every entry
here is either a command that exists on this system or a shell feature fish
actually has, and the `system` field is an example worth running here. Nothing
in this file imports GTK, so it can be checked standalone:

    python3 ~/.config/hypr/panels/cmds_data.py --check

Fields
------
name     the command as typed
desc     one line: what it does
syntax   the shape of the call, <angle> = you supply it, [square] = optional
example  a plain, generally useful invocation
system   an invocation that means something on THIS machine (config paths,
         Waybar/Hyprland, the dotfiles repo, the installed models)
opts     the few flags actually worth remembering, ` · `-separated
related  neighbouring commands, ` · `-separated
warn     what goes wrong, and how to check before running -- ONLY where the
         mistake is real (destructive, irreversible, or silently wrong)
keys     extra search words, so descriptive searches land ("delete file" -> rm)

Keep `warn` rare. A warning on every second entry trains you to skip them.
"""


import re


def E(name, desc, syntax="", example="", system="", opts="", related="",
      warn="", keys=""):
    return {"name": name, "desc": desc, "syntax": syntax, "example": example,
            "system": system, "opts": opts, "related": related, "warn": warn,
            "keys": keys}


SECTIONS = [

    # ------------------------------------------------------------------ #
    ("Navigation", [
        E("cd", "Change the working directory",
          syntax="cd [<dir>]",
          example="cd ~/Documents",
          system="cd ~/.config/hypr/conf.d",
          opts="cd -  back to previous · cd  home · cd ..  up one",
          related="pwd · z · ls",
          keys="change directory move into folder navigate open enter"),

        E("pwd", "Print the directory you are currently in",
          syntax="pwd",
          example="pwd",
          related="cd · prompt shows this already",
          keys="where am i current path working directory"),

        E("ls / eza", "List directory contents (eza is the modern one, installed)",
          syntax="eza [options] [<dir>]",
          example="eza -la",
          system="eza -la --git ~/.config/hypr/panels",
          opts="-l long · -a hidden · -h human sizes · --tree · --git · -s modified sort",
          related="tree · fd · stat",
          keys="list files show directory contents dir contents folder"),

        E("tree", "Show a directory as an indented tree",
          syntax="tree [-L <depth>] [<dir>]",
          example="tree -L 2",
          system="tree -L 2 ~/.config/waybar",
          opts="-L depth limit · -a hidden · -d directories only · -I 'pat' ignore",
          related="eza --tree · fd",
          keys="tree structure hierarchy nested folders overview"),

        E("z / zi", "Jump to a directory you have used before (zoxide, wired into fish)",
          syntax="z <partial-name>",
          example="z downloads",
          system="z hypr      # jumps to ~/.config/hypr from anywhere",
          opts="zi  pick interactively with fzf · z -  previous · zoxide query -l  see the database",
          related="cd · fzf · Alt-C",
          keys="jump smart cd frecent directory shortcut fast navigate"),

        E("prevd / nextd", "Walk back and forward through this shell's directory history (fish)",
          syntax="prevd | nextd | dirh",
          example="prevd",
          opts="Alt-Left / Alt-Right do the same · dirh lists the history",
          related="cd - · z -",
          keys="back forward directory history previous folder undo cd"),

        E("pushd / popd", "Remember a directory, go elsewhere, come back",
          syntax="pushd <dir> … popd",
          example="pushd /tmp; ls; popd",
          related="prevd · dirs · z",
          keys="stack directory temporarily return come back"),
    ]),

    # ------------------------------------------------------------------ #
    ("Files & Directories", [
        E("cp", "Copy files and directories",
          syntax="cp [options] <source> <destination>",
          example="cp notes.txt notes.bak.txt",
          system="cp -r ~/.config/waybar ~/.config/waybar.bak",
          opts="-r recursive (needed for folders) · -i ask before overwrite · "
               "-n never overwrite · -a preserve everything · -v verbose",
          related="mv · rsync · install",
          warn="cp overwrites the destination silently. Use -i (ask) or -n "
               "(refuse) when the destination may already exist.",
          keys="copy duplicate folder directory file backup clone"),

        E("mv", "Move or rename files and directories",
          syntax="mv [options] <source> <destination>",
          example="mv draft.md final.md",
          system="mv ~/Downloads/wallpaper.png ~/Pictures/walls/",
          opts="-i ask before overwrite · -n never overwrite · -v verbose",
          related="cp · rename · trash",
          warn="mv onto an existing file replaces it with no undo. `mv -i` asks; "
               "`ls <destination>` first if you are unsure it is free.",
          keys="move rename relocate file folder"),

        E("rm", "Delete files (and with -r, directories)",
          syntax="rm [options] <file>…",
          example="rm old-notes.txt",
          system="rm -rf ~/.cache/thumbnails/*",
          opts="-r recursive · -f force, no prompts · -i ask each · -v verbose · "
               "-I ask once for 3+ files or a recursive delete",
          related="trash · rmdir · find -delete",
          warn="There is no undo and no trash: rm -rf removes a whole tree "
               "instantly, and a stray space (`rm -rf ~ /foo`) or an unquoted "
               "variable can widen the target enormously. Check first — run the "
               "same pattern through `ls` (`ls ~/.cache/thumbnails/*`), quote "
               "paths with spaces, and prefer `rm -rI`. For anything you might "
               "want back, use `trash` instead; it is installed.",
          keys="delete remove erase destroy file folder directory get rid of"),

        E("trash", "Delete to the desktop trash, so it can be restored (trash-cli)",
          syntax="trash <file>…",
          example="trash old-notes.txt",
          opts="trash-list  what is in there · trash-restore  put one back · "
               "trash-empty  purge",
          related="rm · gio trash",
          keys="delete safely recoverable undo remove restore recycle bin"),

        E("mkdir", "Create a directory",
          syntax="mkdir [-p] <dir>",
          example="mkdir notes",
          system="mkdir -p ~/.config/hypr/backups/2026-09-05-test",
          opts="-p create parents, and no error if it exists · -v verbose",
          related="rmdir · touch",
          keys="create make new folder directory"),

        E("rmdir", "Remove an empty directory (refuses if anything is inside)",
          syntax="rmdir <dir>",
          example="rmdir old-empty-folder",
          related="rm -r · trash",
          keys="delete remove empty folder directory safe"),

        E("touch", "Create an empty file, or update a file's timestamp",
          syntax="touch <file>",
          example="touch notes.md",
          related="mkdir · stat · nvim",
          keys="create new empty file make timestamp"),

        E("ln -s", "Create a symbolic link (a pointer to another path)",
          syntax="ln -s <target> <link-name>",
          example="ln -s ~/Documents/notes ~/notes",
          system="ln -s ~/Obsidian/ObsidianMain/arch-linux ~/arch",
          opts="-s symbolic (what you almost always want) · -f replace an existing link · "
               "-n treat an existing link as a file, not a directory",
          related="readlink · ls -l · stat",
          keys="symlink shortcut link alias pointer soft link"),

        E("stat", "Show a file's size, permissions, owner and timestamps",
          syntax="stat <file>",
          example="stat notes.md",
          system="stat -c '%a %U %n' ~/.ssh/id_ed25519",
          opts="-c '%a %n' just the octal mode and name",
          related="ls -l · file · du",
          keys="file info metadata permissions size owner modified date"),

        E("file", "Say what a file actually is, regardless of its extension",
          syntax="file <path>",
          example="file mystery.bin",
          related="stat · xdg-mime",
          keys="identify type what kind of file format detect"),

        E("du", "Show how much disk space files and folders use",
          syntax="du -sh <path>…",
          example="du -sh ~/Downloads",
          system="du -sh ~/.cache/* | sort -h | tail -10",
          opts="-s summary only · -h human readable · -d 1 one level deep",
          related="df · ncdu · sort -h",
          keys="disk usage size how big space folder taking up"),

        E("df", "Show free space per mounted filesystem",
          syntax="df -h [<path>]",
          example="df -h",
          system="df -h /        # the SATA SSD root, before a big -Syu",
          opts="-h human readable · -i inodes instead of bytes",
          related="du · lsblk",
          keys="free space disk full remaining capacity storage"),
    ]),

    # ------------------------------------------------------------------ #
    ("Searching", [
        E("find", "Find files by name, type, age or size — and act on them",
          syntax="find <dir> [tests] [action]",
          example="find . -name '*.md'",
          system="find ~/.config/hypr -name '*.conf' -mtime -7",
          opts="-name / -iname pattern · -type f|d · -mtime -7 changed this week · "
               "-size +100M · -maxdepth 2 · -exec <cmd> {} +",
          related="fd · rg · xargs",
          warn="`-delete` and `-exec rm` act on every match at once. Run the "
               "command with no action first and read the list, then add the action.",
          keys="find search locate files by name type size date older"),

        E("fd", "Find files, fast, with sane defaults (respects .gitignore)",
          syntax="fd [options] <pattern> [<dir>]",
          example="fd todo",
          system="fd -e py . ~/.config/hypr/panels",
          opts="-e ext by extension · -t f|d files or dirs · -H include hidden · "
               "-I ignore .gitignore · -x <cmd> run per result",
          related="find · rg · fzf",
          keys="find search files fast filename pattern locate"),

        E("grep", "Search for text inside files",
          syntax="grep [options] <pattern> <path>",
          example="grep -rn 'TODO' .",
          system="grep -rn 'position' ~/.config/waybar/config.jsonc",
          opts="-r recursive · -n line numbers · -i ignore case · -w whole word · "
               "-v invert · -l names only · -C 3 context lines",
          related="rg · fd · sed · awk",
          keys="search text inside files pattern find string match content"),

        E("rg", "ripgrep — grep, but fast and .gitignore-aware (installed)",
          syntax="rg [options] <pattern> [<path>]",
          example="rg 'function foo'",
          system="rg 'custom/ai' ~/.config/waybar",
          opts="-i ignore case · -w whole word · -t py by file type · -g '*.conf' glob · "
               "-l names only · -C 3 context · --hidden · -F literal, no regex",
          related="grep · fd · fzf",
          keys="search text fast ripgrep find string in files code search"),

        E("fzf", "Fuzzy-pick from any list (wired into fish: Ctrl-R / Ctrl-T / Alt-C)",
          syntax="<command> | fzf",
          example="fd -t f | fzf",
          system="rg --files ~/.config | fzf | xargs nvim",
          opts="Ctrl-R history search · Ctrl-T insert a file path · Alt-C cd into a directory · "
               "-m multi-select · --preview 'bat {}'",
          related="zoxide zi · rg · xargs",
          keys="fuzzy find picker interactive select search history filter"),

        E("type / which", "Show what a name really runs — binary, function or abbreviation",
          syntax="type -a <name>",
          example="type -a python",
          system="type -a wbr    # reveals it is a fish abbreviation, not a program",
          opts="type -a all definitions · which -a only real binaries on PATH",
          related="abbr --list · command -v · man",
          keys="where is command located path which binary what runs alias"),

        E("man / --help", "Read a command's own documentation",
          syntax="man <command>   |   <command> --help",
          example="man rsync",
          opts="inside man: / search · n next match · q quit · man -k <word> search by topic",
          related="tldr · info · less",
          keys="help manual documentation how to use options reference"),
    ]),

    # ------------------------------------------------------------------ #
    ("Viewing & Editing", [
        E("cat", "Print a whole file (or join several)",
          syntax="cat <file>…",
          example="cat notes.md",
          related="bat · less · head · tail",
          keys="print show display file contents read output"),

        E("bat", "cat with syntax highlighting, line numbers and paging",
          syntax="bat [options] <file>",
          example="bat script.py",
          system="bat ~/.config/hypr/conf.d/keybinds.conf",
          opts="-p plain, no decorations · -n line numbers only · -l <lang> force language · "
               "-r 10:40 line range",
          related="cat · less · nvim",
          keys="view file highlighted pretty print read source code"),

        E("less", "Page through long output without loading it all at once",
          syntax="<command> | less   |   less <file>",
          example="journalctl -b | less",
          opts="/ search · n / N next-previous match · g top · G bottom · q quit · -S no wrap",
          related="bat · head · tail · more",
          keys="page scroll view long output read pager"),

        E("head / tail", "Show the first or last lines of a file or stream",
          syntax="head -n <N> <file>   |   tail -n <N> <file>",
          example="tail -n 50 app.log",
          system="tail -n 30 /var/log/pacman.log",
          opts="-n N how many lines · tail -f follow live · tail -F follow across rotation",
          related="less · journalctl -f · watch",
          keys="first last lines beginning end follow live log tail"),

        E("nvim", "Neovim — the editor here, configured as LazyVim",
          syntax="nvim [<file>]",
          example="nvim notes.md",
          system="nvim ~/.config/hypr/conf.d/keybinds.conf",
          opts="i insert · Esc back to normal · :w save · :q quit · :wq save+quit · :q! discard · "
               "Space leader: <Space>ff files, <Space>fg live grep, <Space>e file tree · "
               ":Lazy plugins · :Mason language servers · :checkhealth",
          related="code · bat · git difftool",
          keys="edit editor text vim neovim lazyvim modify write file"),

        E("code", "Open VS Code (also on SUPER+C)",
          syntax="code [<path>]",
          example="code .",
          system="code ~/Obsidian/ObsidianMain/arch-linux",
          related="nvim · thunar",
          keys="editor ide vscode visual studio open project gui"),

        E("diff", "Show what differs between two files",
          syntax="diff -u <old> <new>",
          example="diff -u config.old config.new",
          system="diff -u ~/.config/hypr/backups/2026-09-05-cmds-cheatsheet/keybinds.conf \\\n"
                 "        ~/.config/hypr/conf.d/keybinds.conf",
          opts="-u unified, the readable format · -r recursive · -q just say if they differ · "
               "--color=always",
          related="git diff · cmp · meld",
          keys="compare difference changed between files what changed backup"),

        E("wc", "Count lines, words or characters",
          syntax="wc [-l|-w|-c] <file>",
          example="wc -l notes.md",
          system="rg --files ~/.config/hypr | wc -l",
          opts="-l lines · -w words · -c bytes",
          related="sort · uniq · rg -c",
          keys="count lines words how many number of"),
    ]),

    # ------------------------------------------------------------------ #
    ("Permissions", [
        E("ls -l  (reading permissions)", "How to read the -rwxr-xr-x column",
          syntax="ls -l <path>",
          example="ls -l script.sh",
          opts="first char: - file, d directory, l symlink · then three triplets: "
               "owner, group, everyone · r read (4) · w write (2) · x execute (1, "
               "and for a directory: may enter it) · so 755 = rwx r-x r-x, 644 = rw- r-- r--",
          related="stat · chmod · chown · id",
          keys="permissions read write execute rwx octal understand meaning 755 644"),

        E("chmod", "Change who may read, write or execute a file",
          syntax="chmod <mode> <file>",
          example="chmod +x script.sh",
          system="chmod 600 ~/.ssh/id_ed25519    # ssh refuses a key others can read",
          opts="+x make executable · 644 normal file · 755 script or directory · "
               "600 private (keys) · -R recursive",
          related="chown · stat · umask · ls -l",
          warn="`chmod -R 777` on a home or config directory makes everything "
               "world-writable and breaks tools that check permissions — ssh and "
               "gpg refuse to use keys that are too open. Check the current mode "
               "with `stat -c '%a %n' <file>` before changing it, and never use "
               "-R on ~ or /.",
          keys="permissions change executable chmod 755 644 600 write access denied"),

        E("chown", "Change the owner (and group) of a file",
          syntax="sudo chown <user>[:<group>] <file>",
          example="sudo chown $USER:$USER file.txt",
          system="sudo chown -R $USER:$USER ~/.config/waybar",
          opts="-R recursive · :group changes only the group · --from=<old> only if currently owned by",
          related="chmod · id · groups · stat",
          warn="Run against the wrong path — especially with -R, or with a typo "
               "in an absolute path — this hands system files to your user and can "
               "leave the system unbootable. Echo the path first, or run `ls -ld "
               "<path>` to confirm you are pointing where you think.",
          keys="owner ownership change user group chown root permission denied"),

        E("sudo", "Run a single command as root",
          syntax="sudo <command>",
          example="sudo pacman -Syu",
          system="sudo systemctl restart NetworkManager",
          opts="sudo -l what you are allowed to run · sudo !! rerun the last command as root · "
               "sudo -e <file> edit safely · -u <user> run as someone else",
          related="su · pkexec · doas",
          warn="sudo removes every guard rail: a mistyped path in a root command "
               "can take out the system, and this machine dual-boots, so /boot and "
               "the EFI partition matter to Windows too. Read the whole line before "
               "Enter, be sceptical of anything that says to pipe a download into a "
               "shell (`curl … | sudo sh`), and take a Timeshift snapshot before "
               "system-wide changes.",
          keys="root admin superuser permission denied privileges elevate"),

        E("id / groups", "Show your user, groups and their ids",
          syntax="id [<user>]   |   groups",
          example="id",
          system="groups        # wheel, video, input, … decide what you may do without sudo",
          related="chown · usermod · getent",
          keys="user id groups membership wheel who am i uid gid"),

        E("umask", "Set the default permissions for newly created files",
          syntax="umask [<mask>]",
          example="umask",
          opts="022 (typical) -> new files 644, new directories 755",
          related="chmod · stat",
          keys="default permissions new files mask umask create"),
    ]),

    # ------------------------------------------------------------------ #
    ("Processes & System", [
        E("ps", "List running processes",
          syntax="ps aux [| grep <name>]",
          example="ps aux | rg firefox",
          system="ps aux | rg '[w]aybar'",
          opts="aux everything · -ef same, other format · -o pid,comm,%cpu choose columns",
          related="btop · pgrep · kill",
          keys="processes running list what is running pid program"),

        E("btop / htop", "Interactive live view of CPU, memory and processes",
          syntax="btop",
          example="btop",
          opts="in btop: f filter · k kill selected · Esc menu · q quit",
          related="ps · free · systemctl · sysinfo hover card on the bar",
          keys="monitor cpu memory usage top task manager performance live"),

        E("kill / pkill / killall", "Stop a process",
          syntax="kill <pid>   |   pkill -f <pattern>   |   killall <name>",
          example="pkill -f 'python3 .*server.py'",
          system="killall waybar; hyprctl dispatch exec waybar   # the documented safe restart",
          opts="(default) TERM, asks it to exit cleanly · -9 KILL, unconditional · "
               "pkill -f matches the whole command line · pgrep -a <pat> to preview the match",
          related="ps · pgrep · systemctl restart",
          warn="-9 gives the process no chance to save or clean up, and a loose "
               "`pkill -f` pattern can match far more than you meant. Preview it "
               "with `pgrep -af <pattern>` first, and try plain kill before -9. "
               "(On Waybar specifically, do not use SIGUSR2 to reload — it "
               "segfaults while a media player is running; restart it instead.)",
          keys="kill stop end terminate process force quit hung frozen restart"),

        E("systemctl", "Control system and user services",
          syntax="systemctl [--user] <action> <unit>",
          example="systemctl status bluetooth",
          system="systemctl --user status taskbar-tick.timer",
          opts="status · start · stop · restart · enable --now start now and at boot · "
               "disable · list-units --failed · --user for your own session units · "
               "daemon-reload after editing a unit file",
          related="journalctl · systemd-analyze · loginctl",
          warn="Disabling a unit you depend on (NetworkManager, bluetooth, the "
               "display stack) leaves the machine without it after the next boot, "
               "when it is hardest to fix. Check `systemctl status <unit>` and "
               "confirm what it does before disabling, and prefer `stop` (this "
               "boot only) while testing.",
          keys="service start stop restart enable disable daemon unit systemd boot"),

        E("journalctl", "Read the system and session logs",
          syntax="journalctl [options]",
          example="journalctl -b -p err",
          system="journalctl --user -b | rg -i hypr",
          opts="-b this boot · -p err only errors · -u <unit> one service · -f follow live · "
               "--since '10 min ago' · --user your session · -k kernel only · -e jump to end",
          related="coredumpctl · dmesg · systemctl status · tail -f",
          keys="logs errors journal debug why crashed system log messages"),

        E("coredumpctl", "Inspect crashes that produced a core dump",
          syntax="coredumpctl [list|info] [<program>]",
          example="coredumpctl list",
          system="coredumpctl info waybar    # the reload-crash history lives here",
          opts="list all · info <name> most recent, with a backtrace · -1 latest only",
          related="journalctl · gdb",
          keys="crash segfault core dump backtrace why did it crash"),

        E("free / uptime", "Memory in use, and how long the machine has been up",
          syntax="free -h   |   uptime",
          example="free -h",
          system="free -h        # 16 GB total on this machine",
          opts="free -h human readable · -s 2 refresh every 2s · uptime shows load average",
          related="btop · df · watch",
          keys="memory ram usage free available load uptime how long running"),

        E("hyprctl", "Query and control Hyprland at runtime",
          syntax="hyprctl <command>",
          example="hyprctl monitors",
          system="hyprctl clients | rg -A2 class      # find a window's class for a rule",
          opts="monitors resolution+Hz · clients open windows · activewindow · "
               "reload re-read the config · dispatch exec <cmd> · keyword <name> <value> "
               "set an option live · devices",
          related="hyprland.conf · waybar · SUPER+/ keybind sheet",
          keys="hyprland compositor window manager reload monitors windows wayland"),

        E("uname / fastfetch", "Identify the kernel and summarise the system",
          syntax="uname -a   |   fastfetch",
          example="uname -r",
          system="fastfetch     # runs automatically in every new fish shell",
          opts="uname -r kernel release · -a everything",
          related="hostnamectl · lscpu · lsblk",
          keys="kernel version system info specs summary what am i running"),

        E("watch", "Re-run a command every few seconds and watch the output change",
          syntax="watch -n <seconds> <command>",
          example="watch -n 2 free -h",
          system="watch -n 5 'checkupdates | wc -l'",
          opts="-n seconds · -d highlight differences · -t no header",
          related="tail -f · btop",
          keys="repeat monitor every few seconds refresh live loop poll"),
    ]),

    # ------------------------------------------------------------------ #
    ("Disks & Storage", [
        E("lsblk", "List block devices, partitions and mount points",
          syntax="lsblk [-f]",
          example="lsblk -f",
          system="lsblk -f       # NVMe = Windows 11, SATA SSD = Arch on this machine",
          opts="-f filesystems, labels and UUIDs · -o NAME,SIZE,MOUNTPOINTS choose columns",
          related="df · blkid · mount · fdisk -l",
          keys="disks partitions drives mount points block devices storage layout"),

        E("mount / umount", "Attach or detach a filesystem",
          syntax="sudo mount <device> <dir>   |   sudo umount <dir>",
          example="sudo mount /dev/sdb1 /mnt",
          opts="mount with no arguments lists what is mounted · -o ro read-only · "
               "umount -l lazy detach",
          related="lsblk · findmnt · udisksctl",
          keys="mount usb drive attach external disk unmount eject"),

        E("dd", "Copy raw blocks between devices or files (disk images, bootable USBs)",
          syntax="sudo dd if=<source> of=<destination> bs=4M status=progress",
          example="sudo dd if=arch.iso of=/dev/sdX bs=4M status=progress conv=fsync",
          opts="if input file · of OUTPUT — a device here is overwritten entirely · "
               "bs=4M block size · status=progress show progress",
          related="lsblk · cp · rsync · cat",
          warn="dd writes straight past the filesystem: one wrong letter in `of=` "
               "overwrites a real disk, and on this dual-boot machine that can "
               "destroy the Windows NVMe or the boot partition with no recovery "
               "short of a restore. Confirm the target immediately before running "
               "— `lsblk -f` and check the SIZE and MODEL are the USB stick, not "
               "an internal drive — and never point `of=` at a device you did not "
               "just verify.",
          keys="write image iso usb bootable raw copy disk clone burn"),

        E("mkfs", "Create a filesystem — i.e. format a partition",
          syntax="sudo mkfs.<type> <partition>",
          example="sudo mkfs.ext4 /dev/sdX1",
          related="lsblk · blkid · fdisk · parted",
          warn="Formatting erases everything on that partition instantly, with no "
               "confirmation beyond the one you type. Partitioning and formatting "
               "on this machine also sit next to the Windows and EFI partitions, "
               "where a mistake breaks the dual boot. Verify with `lsblk -f` that "
               "the partition holds what you think, make sure it is not mounted, "
               "and take a Timeshift snapshot before touching the disk at all.",
          keys="format partition filesystem erase ext4 fat32 create new"),

        E("timeshift", "Take and restore system snapshots — the undo button for changes",
          syntax="sudo timeshift --create --comments '<why>'",
          example="sudo timeshift --create --comments 'before nvidia driver update'",
          system="sudo timeshift --list",
          opts="--create take one now · --list show existing · --restore interactive restore · "
               "--comments label it so it is findable later",
          related="pacman · dd · rsync",
          keys="snapshot backup restore undo rollback before risky change safety"),
    ]),

    # ------------------------------------------------------------------ #
    ("Networking", [
        E("nmcli", "Control NetworkManager — the Wi-Fi backend on this system",
          syntax="nmcli <object> <command>",
          example="nmcli device wifi list",
          system="nmcli device wifi connect '<SSID>' --ask    # the Waybar Wi-Fi panel shells out to this",
          opts="device status all interfaces · device wifi list scan · "
               "device wifi connect <ssid> --ask prompt for the password · "
               "connection show saved profiles · connection up|down <name> · "
               "radio wifi on|off",
          related="ip · ping · nm-connection-editor · Waybar Wi-Fi panel",
          keys="wifi network connect internet wireless ssid password nmcli disconnect"),

        E("ip", "Show addresses, links and routes",
          syntax="ip <object> <command>",
          example="ip a",
          system="ip r        # which interface and gateway traffic actually leaves by",
          opts="ip a addresses · ip r routes · ip link interfaces up/down · "
               "ip -br a brief one-line-per-interface view",
          related="nmcli · ping · ss",
          keys="ip address network interface route gateway what is my ip local"),

        E("ping", "Check whether a host answers, and how fast",
          syntax="ping [-c <count>] <host>",
          example="ping -c 4 archlinux.org",
          system="ping -c 3 1.1.1.1     # if this works but names fail, it is DNS",
          opts="-c N stop after N · -i interval seconds",
          related="ip · getent hosts · curl · ss",
          keys="network test connectivity reachable online internet working latency"),

        E("getent hosts", "Resolve a name the way the whole system resolves it (DNS check)",
          syntax="getent hosts <name>",
          example="getent hosts archlinux.org",
          related="ping · nmcli · curl",
          keys="dns resolve name lookup hostname not resolving domain"),

        E("ss", "List open sockets — what is listening, and on which port",
          syntax="ss -tulpn",
          example="ss -tulpn",
          system="ss -tlpn | rg 11434     # Ollama's port, when it is running",
          opts="-t TCP · -u UDP · -l listening only · -p owning process · -n numeric ports",
          related="ip · curl · systemctl",
          keys="ports listening open sockets network connections what is using port"),

        E("curl", "Make an HTTP request from the terminal",
          syntax="curl [options] <url>",
          example="curl -s https://api.github.com/zen",
          system="curl -s http://localhost:11434/api/tags | jq '.models[].name'   # local Ollama models",
          opts="-s silent · -I headers only · -L follow redirects · -o <file> save · "
               "-O keep the remote name · -X POST -d '<body>'",
          related="wget · jq · ss",
          warn="Never pipe a downloaded script straight into a shell "
               "(`curl … | sh`, worse with sudo) unless you trust the source and "
               "have read it. Download it first, open it, then run it.",
          keys="http request download api rest url fetch get post web"),

        E("wget", "Download a file over HTTP(S)",
          syntax="wget [options] <url>",
          example="wget https://example.com/file.tar.gz",
          opts="-c resume an interrupted download · -O <name> save as · -q quiet",
          related="curl · aria2c",
          keys="download file url fetch save internet get"),

        E("bluetoothctl", "Pair and connect Bluetooth devices",
          syntax="bluetoothctl [<command>]",
          example="bluetoothctl devices",
          system="bluetoothctl connect <MAC>    # the Waybar BT panel drives this",
          opts="power on · scan on · pair <mac> · trust <mac> · connect <mac> · "
               "info <mac> · devices list known",
          related="nmcli · Waybar Bluetooth panel · pactl",
          keys="bluetooth pair connect headphones headset device wireless audio"),
    ]),

    # ------------------------------------------------------------------ #
    ("Arch Linux / pacman / yay", [
        E("pacman -Syu", "Full system upgrade — the only correct way to update Arch",
          syntax="sudo pacman -Syu",
          example="sudo pacman -Syu",
          system="checkupdates; and sudo pacman -Syu     # see the list first, then upgrade",
          opts="-Syu sync database and upgrade everything · --noconfirm skip prompts (careful) · "
               "-Syuw download only",
          related="checkupdates · yay -Syu · pacdiff · timeshift",
          warn="Never upgrade only part of the system: `pacman -Sy <pkg>` refreshes "
               "the database and installs one new package against old libraries, "
               "which is the classic way to break an Arch install. Always -Syu the "
               "whole system. Read the output for .pacnew files and Arch news "
               "before a large upgrade, and snapshot first when it includes the "
               "kernel or the NVIDIA driver.",
          keys="update upgrade system packages arch pacman latest sync"),

        E("pacman -S", "Install a package from the repositories",
          syntax="sudo pacman -S <package>",
          example="sudo pacman -S ripgrep",
          opts="-S install · --needed skip ones already current · -Sy… never on its own",
          related="pacman -Ss · yay -S · pacman -Rns",
          keys="install package add software program get"),

        E("pacman -Rns", "Remove a package, its unneeded dependencies and its config",
          syntax="sudo pacman -Rns <package>",
          example="sudo pacman -Rns htop",
          opts="-R remove · -n also remove its config files · -s also unneeded dependencies · "
               "-c cascade: removes everything that depends on it",
          related="pactree · pacman -Qtdq · pacman -Qi",
          warn="Removing something the desktop depends on can take Hyprland, "
               "Waybar or the graphics stack with it, and -c cascades that "
               "deliberately. Check who needs it first — `pactree -r <package>` "
               "lists the reverse dependencies — and read the removal list pacman "
               "prints before answering yes.",
          keys="remove uninstall delete package purge clean software"),

        E("pacman -Ss / -Si", "Search the repositories, or show details of one package",
          syntax="pacman -Ss <term>   |   pacman -Si <package>",
          example="pacman -Ss wayland screenshot",
          related="yay -Ss · pacman -Qs · archlinux.org/packages",
          keys="search find package available repository what provides info"),

        E("pacman -Q…", "Query what is installed locally",
          syntax="pacman -Q<flags> [<arg>]",
          example="pacman -Qe",
          system="pacman -Qo /usr/bin/waybar     # which package owns this file",
          opts="-Q all installed · -Qe explicitly installed by you · -Qs search installed · "
               "-Ql <pkg> files it installed · -Qo <file> owning package · "
               "-Qi <pkg> details · -Qtdq orphans",
          related="pacman -Ss · pactree · pacman.log",
          keys="installed list query what package owns file which version have"),

        E("checkupdates", "List pending updates safely, without touching the database",
          syntax="checkupdates",
          example="checkupdates",
          system="checkupdates | wc -l     # the count the Waybar alerts pill shows",
          related="pacman -Syu · yay -Qua",
          keys="pending updates available how many check new upgrade list"),

        E("yay / paru", "AUR helper — build and install packages from the AUR",
          syntax="yay -S <package>",
          example="yay -S visual-studio-code-bin",
          system="yay -Syu      # upgrades repo packages and AUR builds together",
          opts="-S install · -Syu upgrade everything · -Ss search AUR + repos · "
               "-Yc clean unneeded dependencies · -Qua list AUR updates",
          related="pacman · paru · makepkg",
          warn="AUR packages are user-submitted build scripts that run on your "
               "machine. Read the PKGBUILD when the helper offers it — especially "
               "for anything unfamiliar or recently changed — rather than pressing "
               "through the prompts.",
          keys="aur install package yay paru build unofficial community software"),

        E("pacdiff", "Merge the .pacnew config files an upgrade left behind",
          syntax="sudo DIFFPROG=nvim pacdiff",
          example="sudo pacdiff",
          opts="prompts per file: view the diff, keep yours, take the new one, merge",
          related="pacman -Syu · diff · nvim",
          keys="pacnew pacsave config files after update merge leftover"),

        E("pacman log", "See exactly what was installed, upgraded or removed, and when",
          syntax="tail -n <N> /var/log/pacman.log",
          example="tail -n 50 /var/log/pacman.log",
          system="rg 'nvidia|linux ' /var/log/pacman.log | tail -20",
          related="pacman -Q · journalctl · timeshift",
          keys="history what did i install when upgraded log changed packages"),
    ]),

    # ------------------------------------------------------------------ #
    ("Git", [
        E("git status", "What is changed, staged and untracked right now",
          syntax="git status [-sb]",
          example="git status -sb",
          system="gs            # fish abbreviation for git status",
          opts="-s short format · -sb short plus branch line",
          related="git diff · git add · git log",
          keys="status changes modified staged untracked what changed repo state"),

        E("git add", "Stage changes for the next commit",
          syntax="git add <path>…",
          example="git add .",
          system="ga file.py    # abbreviation; `cfg add` for the ~/.config repo",
          opts="-p choose hunk by hunk (the good habit) · -A everything including deletions · "
               "-u only tracked files",
          related="git status · git restore --staged · git commit",
          keys="stage add files index prepare commit include"),

        E("git commit", "Record the staged changes as a commit",
          syntax="git commit -m '<message>'",
          example="git commit -m 'Fix waybar module spacing'",
          system="gc -m '…'     # abbreviation",
          opts="-m message · -a stage tracked files first · --amend rewrite the last commit · "
               "-v show the diff while writing the message",
          related="git add · git log · git push",
          warn="`--amend` replaces the previous commit with a new one. That is "
               "fine locally, but if the original was already pushed the histories "
               "diverge and the next push is refused (or needs a force). Check "
               "with `git log origin/<branch>..HEAD` that the commit is still "
               "local before amending.",
          keys="commit save record snapshot changes message history"),

        E("git diff", "Show what changed, line by line",
          syntax="git diff [--staged] [<path>]",
          example="git diff",
          system="gd            # abbreviation · `git diff --staged` for what is about to commit",
          opts="--staged what is staged · HEAD~1 against the previous commit · "
               "--stat summary only · -- <path> limit to a file",
          related="git status · git log -p · diff",
          keys="diff changes what changed compare review before commit"),

        E("git log", "Browse the commit history",
          syntax="git log [options]",
          example="git log --oneline --graph --decorate -20",
          system="gl            # abbreviation for exactly that command",
          opts="--oneline compact · --graph branch shape · -p with diffs · "
               "-<N> last N · --author=<who> · -- <path> history of one file",
          related="git show · git blame · git reflog",
          keys="history log commits past who changed when browse"),

        E("git switch / branch", "Move between branches, or make one",
          syntax="git switch <branch>   |   git switch -c <new-branch>",
          example="git switch -c feature/waybar-tweak",
          opts="-c create and switch · git branch list · git branch -d <name> delete merged · "
               "git switch - previous branch",
          related="git merge · git stash · git checkout",
          keys="branch switch create checkout change new feature move between"),

        E("git restore", "Throw away uncommitted changes, or unstage them",
          syntax="git restore [--staged] <path>",
          example="git restore src/main.py",
          opts="--staged unstage but keep the edits · --source=HEAD~1 restore an older version · "
               ". everything in the current directory",
          related="git reset · git checkout · git stash",
          warn="`git restore <file>` without --staged discards your uncommitted "
               "edits to that file, and git has no copy of them — this is one of "
               "the few git operations that is genuinely unrecoverable. Run `git "
               "diff <file>` first to see what you are about to lose, or `git "
               "stash` instead, which is reversible.",
          keys="discard undo changes revert file unstage throw away reset working"),

        E("git stash", "Park uncommitted work temporarily and get a clean tree",
          syntax="git stash [push -m '<label>']",
          example="git stash",
          opts="pop reapply and drop · list see them all · apply reapply but keep · "
               "-u include untracked files · drop discard one",
          related="git restore · git switch · git commit",
          keys="stash save temporary shelve park work in progress clean switch"),

        E("git reset", "Move the branch pointer — optionally discarding work",
          syntax="git reset [--soft|--mixed|--hard] <commit>",
          example="git reset --soft HEAD~1",
          opts="--soft keep everything staged (undo just the commit) · "
               "--mixed default, unstage but keep edits · --hard discard everything",
          related="git revert · git restore · git reflog",
          warn="`--hard` deletes uncommitted changes outright, and combined with a "
               "commit-ish it also drops commits from the branch. Committed work "
               "can usually be recovered via `git reflog` for a couple of weeks; "
               "uncommitted work cannot. Prefer --soft or --mixed, and commit or "
               "stash before any --hard.",
          keys="reset undo commit uncommit rollback hard soft discard move back"),

        E("git revert", "Undo a commit by adding a new one that reverses it (safe on shared branches)",
          syntax="git revert <commit>",
          example="git revert a1b2c3d",
          opts="-n stage the reversal without committing yet",
          related="git reset · git log · git cherry-pick",
          keys="undo pushed commit safely reverse revert published shared"),

        E("git pull / push", "Exchange commits with the remote",
          syntax="git pull [--rebase]   |   git push [<remote> <branch>]",
          example="git pull --rebase",
          system="gp            # abbreviation for git push",
          opts="pull --rebase replay your commits on top, no merge bubble · "
               "push -u origin <branch> set upstream the first time · "
               "push --force-with-lease force, but refuse if the remote moved",
          related="git fetch · git remote -v · git log",
          warn="Plain `--force` overwrites the remote branch and can erase "
               "commits someone else pushed. Use `--force-with-lease`, which "
               "refuses when the remote has changed since you last fetched, and "
               "only force-push branches that are yours.",
          keys="push pull sync remote origin upload download fetch share"),

        E("git rebase / merge", "Integrate one branch into another",
          syntax="git rebase <base>   |   git merge <branch>",
          example="git rebase main",
          opts="merge keeps both histories · rebase replays yours on top for a linear history · "
               "rebase -i squash and reorder · --abort get out of a bad one · --continue after fixing conflicts",
          related="git pull --rebase · git log --graph · git switch",
          warn="Rebasing rewrites commits, giving them new hashes. Do it on "
               "branches only you have, never on a branch others have pulled — "
               "they will get a conflicting history. If a rebase goes wrong "
               "mid-way, `git rebase --abort` puts everything back.",
          keys="rebase merge integrate combine branches conflicts linear history"),

        E("git clean", "Delete untracked files from the working tree",
          syntax="git clean -nd   →   git clean -fd",
          example="git clean -nd",
          opts="-n dry run: only lists · -d include directories · -f actually do it · "
               "-x also files ignored by .gitignore",
          related="git status · git stash -u · rm",
          warn="These files are untracked, so git has no copy — once cleaned they "
               "are gone. Always run `git clean -nd` first and read the list; -x "
               "additionally wipes ignored files, which is where build output, "
               ".env files and local secrets usually live.",
          keys="clean remove untracked files delete new junk build artifacts"),

        E("git reflog", "The safety net: every position HEAD has held, including 'lost' commits",
          syntax="git reflog",
          example="git reflog",
          system="git reflog; and git reset --hard HEAD@{3}    # recover after a bad reset",
          related="git reset · git log · git fsck",
          keys="recover lost commits undo mistake rescue history reflog find deleted"),

        E("git -C ~/.config", "Run git against the dotfiles repository from anywhere",
          syntax="git -C <repo> <command>",
          example="git -C ~/.config status -sb",
          system="cfg status -sb    # `cfg` is the fish abbreviation for git -C ~/.config",
          related="git status · abbr · git diff",
          keys="dotfiles config repo track changes without cd elsewhere"),
    ]),

    # ------------------------------------------------------------------ #
    ("Fish / Shell", [
        E("fish vs bash", "The differences that actually bite when copying commands off the web",
          syntax="—",
          example="set -gx VAR value        # not: export VAR=value",
          opts="command substitution: (cmd) not $(cmd) · variables: set VAR val, not VAR=val · "
               "export: set -gx · exit status: $status not $? · "
               "no `&&` chains in scripts — `and` / `or` also work · "
               "arrays are real: $list[1] is the first element (1-indexed)",
          related="set · abbr · bash -c",
          keys="fish bash difference syntax export variable does not work copied command"),

        E("abbr", "Abbreviations: expand to the real command as you type it",
          syntax="abbr -a <name> <expansion>",
          example="abbr -a gs git status",
          system="abbr --list    # gs ga gc gd gp gl cfg wbr are defined in config.fish",
          opts="-a add · --list names · --show full definitions · -e <name> erase · "
               "expansion happens on Space, so the real command stays editable",
          related="alias · function · type -a",
          keys="abbreviation shortcut alias shorthand expand typing shorter"),

        E("alias / function", "Define a command of your own",
          syntax="alias <name>='<command>'   |   function <name> … end",
          example="alias ll='eza -la'",
          system="funcsave ll     # persists it to ~/.config/fish/functions/",
          opts="alias is a thin wrapper around function · funcsave <name> makes it permanent · "
               "funced <name> edit it · functions <name> show it",
          related="abbr · type -a · source",
          keys="alias function custom command define shortcut permanent save"),

        E("set", "Create or change a variable",
          syntax="set [-gx|-Ux|-e] <name> [<value>]",
          example="set -gx EDITOR nvim",
          system="set -Ux OLLAMA_HOST 127.0.0.1:11434",
          opts="-g global to this session · -x exported to child processes · "
               "-U universal: saved, and visible in every fish, forever · "
               "-e erase · set with no arguments lists everything",
          related="fish_add_path · env · echo $VAR",
          warn="`set -U` writes to fish_variables and outlives the terminal, the "
               "session and reboots — a wrong universal variable then follows you "
               "everywhere and is easy to forget. Use -gx for something temporary, "
               "and `set -Ue <name>` to remove a universal one.",
          keys="variable environment set export env value define path"),

        E("fish_add_path", "Add a directory to PATH, permanently and without duplicates",
          syntax="fish_add_path <dir>",
          example="fish_add_path ~/.local/bin",
          system="fish_add_path ~/development/flutter/bin    # how flutter is on PATH here",
          related="set -Ux PATH · type -a · echo $PATH",
          keys="path add directory executable not found command binary permanent"),

        E("history", "Search and reuse previous commands",
          syntax="history [search <term>]",
          example="history search pacman",
          opts="Ctrl-R fuzzy search (fzf) · Up/Down search by the prefix you typed · "
               "history delete --contains <text> · !! the last command",
          related="fzf · Ctrl-R · sudo !!",
          keys="history previous commands recall search past repeat again"),

        E("Key bindings", "The shortcuts worth knowing in this shell",
          syntax="—",
          example="Ctrl-R    fuzzy history search",
          opts="Ctrl-R history · Ctrl-T insert a file path · Alt-C cd somewhere (fzf) · "
               "Alt-←/→ directory history · Ctrl-W delete the word behind · Ctrl-U clear the line · "
               "Ctrl-A/E start/end of line · Ctrl-L clear the screen · Ctrl-C cancel · "
               "Ctrl-D end input / exit · Ctrl-Z suspend, then `fg` to resume · Alt-E edit the line in $EDITOR",
          related="fzf · history · bind",
          keys="keyboard shortcuts keys ctrl alt terminal editing line cancel suspend"),

        E("string", "fish's built-in text manipulation (no sed needed for simple things)",
          syntax="string <subcommand> [options] <input>",
          example="string split ',' 'a,b,c'",
          system="string match -r 'position.*' < ~/.config/waybar/config.jsonc",
          opts="split · join · match -r regex · replace -r · trim · length · upper/lower",
          related="sed · awk · cut · rg",
          keys="string text manipulate split replace match regex fish trim"),

        E("source", "Re-read a config file into the current shell",
          syntax="source <file>",
          example="source ~/.config/fish/config.fish",
          related="exec fish · set · funcsave",
          keys="reload config apply changes shell rc restart fish source"),
    ]),

    # ------------------------------------------------------------------ #
    ("Pipes & Redirection", [
        E("|  (pipe)", "Send one command's output into the next command's input",
          syntax="<command> | <command>",
          example="ps aux | rg firefox",
          system="checkupdates | wc -l",
          related="xargs · tee · rg",
          keys="pipe chain combine commands output into input filter through"),

        E(">  and  >>", "Redirect output into a file — replace, or append",
          syntax="<command> > <file>   |   <command> >> <file>",
          example="eza -la > listing.txt",
          system="hyprctl clients > /tmp/windows.txt",
          opts="> truncate and write · >> append · < read a file as input",
          related="tee · cat · 2>",
          warn="`>` empties the target the moment the command starts — even if the "
               "command then fails, and even if the file was something you needed. "
               "Check with `ls <file>` (or use `>>`) when the name might already "
               "exist, and never redirect into a file the same command is reading.",
          keys="redirect output save to file write append overwrite create"),

        E("2>  and  &>", "Redirect errors, separately or together with normal output",
          syntax="<command> 2> <file>   |   <command> &> <file>",
          example="make 2> errors.log",
          system="hyprctl reload &> /tmp/hypr-reload.log",
          opts="2> errors only · &> both streams · 2>&1 merge errors into output · "
               "&| pipe both streams (fish) · 2>/dev/null discard errors",
          related="| · > · /dev/null",
          keys="stderr errors redirect suppress hide error messages both streams"),

        E("/dev/null", "Throw output away",
          syntax="<command> > /dev/null 2>&1",
          example="noisy-command &> /dev/null",
          related="2> · > · silent flags",
          keys="discard silence suppress quiet hide output null void"),

        E("tee", "Write output to a file AND keep it on screen",
          syntax="<command> | tee [-a] <file>",
          example="make | tee build.log",
          system="echo 'options nvidia …' | sudo tee /etc/modprobe.d/nvidia.conf",
          opts="-a append instead of replacing · the sudo tee form is how you write "
               "to a root-owned file, because `sudo cmd > file` redirects as YOU, not root",
          related="| · > · sponge",
          keys="tee both save and show write file permission denied redirect sudo"),

        E("xargs", "Turn a list of lines into arguments for another command",
          syntax="<command> | xargs [options] <command>",
          example="fd -e log | xargs rm",
          system="rg --files-with-matches 'TODO' ~/.config | xargs nvim",
          opts="-I{} place each item explicitly · -n 1 one at a time · -0 with `fd -0` "
               "or `find -print0` for names with spaces · -p ask before each",
          related="find -exec · fd -x · parallel",
          warn="xargs runs whatever it is given, so a bad list plus a destructive "
               "command deletes the wrong things — and unquoted filenames with "
               "spaces split into several arguments. Preview by piping into `echo` "
               "first, and use -0 with `fd -0` / `find -print0` for odd filenames.",
          keys="xargs arguments apply command to each list batch run for every file"),

        E("sort / uniq", "Order lines, and collapse or count duplicates",
          syntax="sort [options] | uniq [-c]",
          example="sort names.txt | uniq -c | sort -rn",
          system="du -sh ~/.cache/* | sort -h | tail",
          opts="sort -n numeric · -h human sizes (1.2G) · -r reverse · -u unique · "
               "uniq -c count (input must be sorted) · -d duplicates only",
          related="wc · cut · awk",
          keys="sort order alphabetical numeric duplicates count unique lines rank"),

        E("cut", "Take specific fields or columns out of each line",
          syntax="cut -d'<delim>' -f<n>",
          example="cut -d: -f1 /etc/passwd",
          opts="-d delimiter · -f field numbers (1,3 or 2-4) · -c character positions",
          related="awk · string split · column",
          keys="cut columns fields extract split delimiter csv column select"),

        E("awk", "Field-aware text processing — print or compute per line",
          syntax="awk '{print $<n>}'",
          example="ps aux | awk '{print $2, $11}'",
          system="df -h | awk '$6 == \"/\" {print $5}'    # percent used on root",
          opts="$1 $2 … fields · $0 whole line · NF field count · -F',' set the separator · "
               "'/pattern/ {action}' act only on matching lines",
          related="cut · sed · rg",
          keys="awk columns fields print compute sum text processing extract"),

        E("sed", "Stream editor — substitute or delete text",
          syntax="sed 's/<old>/<new>/g' <file>",
          example="sed 's/foo/bar/g' notes.txt",
          system="sed -n '160,175p' ~/.config/hypr/conf.d/keybinds.conf   # print a line range",
          opts="s/// substitute, /g for every match on the line · -n with p print only matches · "
               "-i edit the file in place · '5d' delete line 5",
          related="awk · rg · string replace · nvim",
          warn="`-i` rewrites the file with no copy kept, and a regex that matches "
               "more than you expected changes every one of them at once. Run it "
               "without -i first and read the output, or use `-i.bak` so the "
               "original is still there.",
          keys="sed replace substitute text edit in place regex find and replace"),

        E("jq", "Query and reshape JSON",
          syntax="jq '<filter>' <file>",
          example="curl -s <url> | jq '.'",
          system="jq '.tasks | length' ~/.local/share/taskbar/tasks.json",
          opts="'.' pretty-print · '.key' pick a field · '.[]' iterate an array · "
               "-r raw strings, no quotes · 'map(.name)' transform",
          related="curl · python -m json.tool · rg",
          warn="jq parses strict JSON, so files with comments (Waybar's "
               "config.jsonc, for instance) make it fail with a parse error — that "
               "is the file, not your filter. Use rg or an editor for .jsonc.",
          keys="json parse query filter extract field api pretty print"),
    ]),

    # ------------------------------------------------------------------ #
    ("Archives", [
        E("tar -czf", "Create a compressed archive of files or a directory",
          syntax="tar -czf <archive>.tar.gz <path>…",
          example="tar -czf backup.tar.gz project/",
          system="tar -czf ~/hypr-config-$(date +%F).tar.gz -C ~/.config hypr",
          opts="-c create · -z gzip · -f the archive filename (must come last of these) · "
               "-v list as it goes · -C <dir> change directory first, so paths inside stay relative · "
               "--zstd instead of -z for zstd",
          related="tar -xzf · 7z · rsync · timeshift",
          keys="archive compress backup create tarball zip folder package"),

        E("tar -xzf", "Extract a .tar.gz archive",
          syntax="tar -xzf <archive>.tar.gz [-C <dir>]",
          example="tar -xzf backup.tar.gz",
          opts="-x extract · -t list without extracting · -C <dir> extract somewhere specific",
          related="tar -czf · unzip · 7z x",
          warn="An archive can contain a whole tree — or loose files — and "
               "extracting scatters them across the current directory, silently "
               "overwriting same-named files. List it first (`tar -tzf "
               "<archive> | head`), then extract into a fresh directory with -C.",
          keys="extract unpack decompress open tarball untar archive restore"),

        E("unzip", "Extract a .zip archive",
          syntax="unzip <file>.zip [-d <dir>]",
          example="unzip photos.zip -d photos/",
          opts="-l list contents first · -d target directory · -o overwrite without asking",
          related="7z · tar · zip",
          keys="unzip extract zip open archive decompress unpack"),

        E("7z", "Create or extract 7z, and read most other archive formats",
          syntax="7z <a|x|l> <archive> [<files>]",
          example="7z a archive.7z folder/",
          opts="a add/create · x extract keeping paths · l list · -p password protect",
          related="tar · unzip · zstd",
          keys="7zip archive compress extract password rar list"),

        E("gzip / zstd", "Compress or decompress a single file",
          syntax="gzip <file>   |   gunzip <file>.gz",
          example="gzip big.log",
          opts="gzip -k keep the original · zstd is faster and compresses better · "
               "zstd -d decompress · zcat / zstdcat read without unpacking",
          related="tar · 7z · bat",
          keys="compress single file gzip zstd decompress shrink log"),
    ]),

    # ------------------------------------------------------------------ #
    ("SSH", [
        E("ssh", "Log in to a remote machine",
          syntax="ssh [<user>@]<host>",
          example="ssh user@192.168.1.20",
          opts="-p <port> non-default port · -i <keyfile> pick a key · -v verbose, for debugging · "
               "-N -L 8080:localhost:80 <host> port forward",
          related="ssh-keygen · scp · ~/.ssh/config",
          keys="ssh remote login connect server shell terminal into machine"),

        E("ssh-keygen", "Create an SSH key pair",
          syntax="ssh-keygen -t ed25519 -C '<comment>'",
          example="ssh-keygen -t ed25519 -C 'you@example.com'",
          system="cat ~/.ssh/id_ed25519.pub | wl-copy    # copy the PUBLIC key for GitHub",
          opts="-t ed25519 the modern default · -C a comment to identify it · "
               "-f <path> where to save it",
          related="ssh-copy-id · ssh-add · chmod 600",
          warn="Only ever share the .pub file. The private key (no extension) must "
               "stay on this machine and be readable by you alone — ssh refuses a "
               "key with loose permissions: `chmod 600 ~/.ssh/id_ed25519` and "
               "`chmod 700 ~/.ssh`. Generating into an existing filename overwrites "
               "that key, which locks you out of anything trusting it.",
          keys="ssh key generate create keypair public private github authentication"),

        E("ssh-copy-id", "Install your public key on a server so you can log in without a password",
          syntax="ssh-copy-id [<user>@]<host>",
          example="ssh-copy-id user@192.168.1.20",
          related="ssh-keygen · ssh · authorized_keys",
          keys="ssh copy key passwordless login authorize server setup trust"),

        E("ssh-add", "Load a key into the agent so the passphrase is asked once",
          syntax="ssh-add [<keyfile>]",
          example="ssh-add ~/.ssh/id_ed25519",
          system="eval (ssh-agent -c)    # fish syntax: -c, and (…) not $(…)",
          opts="-l list loaded keys · -d remove one · -D remove all",
          related="ssh-agent · ssh-keygen · keychain",
          keys="ssh agent passphrase remember key load unlock repeatedly asking"),

        E("~/.ssh/config", "Give hosts short names and per-host settings",
          syntax="Host <alias>\\n  HostName <host>\\n  User <user>\\n  IdentityFile <key>",
          example="Host pi\\n  HostName 192.168.1.20\\n  User user",
          opts="then just `ssh pi` · Port, IdentityFile, ForwardAgent all go here · "
               "the file must not be group/world writable",
          related="ssh · scp · rsync",
          keys="ssh config alias shortcut host settings per host identity file"),

        E("scp", "Copy files to or from a remote machine over SSH",
          syntax="scp [-r] <source> <destination>",
          example="scp notes.md user@server:~/",
          opts="-r directories · -P <port> (capital P, unlike ssh) · remote paths look like host:path",
          related="rsync · ssh · sftp",
          keys="copy remote transfer file upload download server scp send"),

        E("rsync", "Sync directories efficiently, locally or over SSH",
          syntax="rsync -avh [--dry-run] <source>/ <destination>/",
          example="rsync -avh --dry-run ~/Documents/ backup/Documents/",
          system="rsync -avh ~/.config/hypr/ ~/backups/hypr/",
          opts="-a preserve everything · -v verbose · -h human sizes · --dry-run change nothing · "
               "--delete make the destination match exactly · --progress",
          related="scp · cp · tar · timeshift",
          warn="A trailing slash on the source means 'the contents of', without it "
               "means 'the directory itself' — the difference silently nests or "
               "scatters files. `--delete` removes anything at the destination "
               "that is not in the source, which erases an unrelated backup if the "
               "paths are wrong. Always run it once with --dry-run and read the "
               "output.",
          keys="sync backup mirror copy directories incremental remote transfer"),

        E("ssh -T git@github.com", "Test that GitHub accepts your SSH key",
          syntax="ssh -T git@github.com",
          example="ssh -T git@github.com",
          related="ssh-keygen · git remote -v · ssh-add",
          keys="github ssh test key working authentication verify git remote"),
    ]),

    # ------------------------------------------------------------------ #
    ("Development Tools", [
        E("flutter", "Flutter SDK — build and run apps",
          syntax="flutter <command>",
          example="flutter run",
          system="flutter doctor -v     # SDK lives in ~/development/flutter, on PATH via config.fish",
          opts="doctor check the toolchain · devices list targets · run -d <id> · "
               "pub get dependencies · clean wipe build output · build apk",
          related="adb · dart · code · nvim",
          keys="flutter dart mobile app android build run emulator sdk"),

        E("adb", "Android Debug Bridge — talk to a connected device or emulator",
          syntax="adb <command>",
          example="adb devices",
          opts="devices list · logcat live device log · install <apk> · "
               "shell open a shell on the device · kill-server when it gets stuck",
          related="flutter · scrcpy",
          keys="android device debug usb phone emulator logcat install apk"),

        E("ollama", "Run local language models",
          syntax="ollama <command> [<model>]",
          example="ollama run qwen2.5-coder:7b",
          system="ollama list      # installed here: qwen2.5-coder:7b, phi4-mini",
          opts="list installed · run <model> chat · ps what is loaded now · "
               "pull <model> download · rm <model> free the disk space · serve run the API",
          related="curl localhost:11434 · btop · free -h",
          warn="Model size is the real constraint on this machine: 16 GB RAM and a "
               "4 GB GTX 1650, so anything past a quantised 7B spills out of VRAM "
               "and runs on the CPU — slow, and heavy on memory. Watch `ollama ps` "
               "and `free -h` when trying a bigger model.",
          keys="ollama local ai llm model run chat inference offline gpu"),

        E("docker", "Run and manage containers",
          syntax="docker <command>",
          example="docker ps -a",
          opts="ps -a all containers · logs -f <name> follow output · "
               "compose up -d start a stack · exec -it <name> fish shell inside · "
               "image ls · stop / rm",
          related="docker compose · systemctl status docker · btop",
          warn="`docker system prune -a` deletes every stopped container, unused "
               "image and build cache, and with `--volumes` it takes named volumes "
               "— which is where container databases live. Run `docker system df` "
               "first to see what would go, and prune volumes only deliberately.",
          keys="docker container image compose run build prune volume stack"),

        E("npm / npx", "Node package manager, and running a package without installing it",
          syntax="npm <command>   |   npx <package>",
          example="npm install",
          opts="install / i dependencies · run <script> · ci clean install from the lockfile · "
               "outdated · npx <tool> run once without a global install",
          related="node · pnpm · package.json",
          keys="node npm javascript install packages dependencies run script build"),

        E("python venv", "An isolated Python environment for a project",
          syntax="python -m venv .venv   →   source .venv/bin/activate.fish",
          example="python -m venv .venv",
          system="source .venv/bin/activate.fish    # the .fish script, not the bash one",
          opts="deactivate to leave · pip install -r requirements.txt · "
               "pip freeze > requirements.txt · python -m pip for the right interpreter",
          related="pip · pipx · python",
          warn="Installing with `sudo pip` into the system Python fights pacman "
               "over the same files and can break packaged tools. Use a venv per "
               "project, or pipx for standalone applications.",
          keys="python virtual environment venv pip install isolated project packages"),

        E("make", "Run the build steps declared in a Makefile",
          syntax="make [<target>]",
          example="make",
          opts="make <target> a specific rule · -j$(nproc) parallel jobs · -n dry run",
          related="cmake · npm run · gcc",
          keys="build compile make target makefile project"),
    ]),
]


# --------------------------------------------------------------------------- #
# helpers                                                                     #
# --------------------------------------------------------------------------- #
def haystack(entry, category):
    """Everything a search query is matched against, lower-cased.

    The category name is included, so a topic search ("network", "git") returns
    the whole section, and `keys` carries the descriptive phrasings the command
    itself never contains ("delete file" -> rm).
    """
    return " ".join((
        entry["name"], entry["desc"], entry["syntax"], entry["example"],
        entry["system"], entry["opts"], entry["related"], entry["keys"],
        category,
    )).lower()


def matcher(query):
    """Build a predicate that tests a haystack against `query`.

    Tokens match at the START of a word, not anywhere inside one: searching
    "rm" then finds `rm`, `rm -rf` and `rmdir`, but not "format" or "confirm" —
    the difference between a two-letter search being useful and being noise.
    Every token must match, so "copy folder" narrows to cp, and an empty query
    matches everything.
    """
    pats = [re.compile(r"(?<![a-z0-9])" + re.escape(t))
            for t in query.lower().split()]

    def test(hay):
        return all(p.search(hay) for p in pats)

    return test


def total():
    return sum(len(items) for _, items in SECTIONS)


if __name__ == "__main__":
    warns = sum(1 for _, items in SECTIONS for e in items if e["warn"])
    print(f"{total()} commands · {len(SECTIONS)} categories · {warns} warnings")
    for name, items in SECTIONS:
        print(f"  {name:<28} {len(items):>3}")
