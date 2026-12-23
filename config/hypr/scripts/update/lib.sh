# Shared checks for arch-update, rescue and rescue-check (docs/recovery.md).
# Everything here is read-only. The ${VAR:-...} inputs exist so a test can feed
# the checks a broken case without breaking the machine.

PACLOG=${PACLOG:-/var/log/pacman.log}
HYPR_CONF=${HYPR_CONF:-$HOME/.config/hypr/hyprland.conf}
MODDIR=${MODDIR:-/usr/lib/modules}
BOOTDIR=${BOOTDIR:-/boot}

if [[ -t 1 ]]; then
    R=$'\e[31m' G=$'\e[32m' Y=$'\e[33m' B=$'\e[1m' N=$'\e[0m'
else
    R='' G='' Y='' B='' N=''
fi

# The TTY console font has no tick or cross.
if [[ ${TERM-} == linux ]]; then YES=OK NO=XX; else YES=✓ NO=✗; fi

FAILS=()
WARNS=()

ok()   { printf '  %s%s%s %s\n' "$G" "$YES" "$N" "$*"; }
warn() { printf '  %s!%s %s\n' "$Y" "$N" "$*"; WARNS+=("$*"); }
bad()  { printf '  %s%s%s %s\n' "$R" "$NO" "$N" "$*"; FAILS+=("$*"); }
head_() { printf '\n%s%s%s\n' "$B" "$*" "$N"; }

# Line number of the last full upgrade in pacman.log (1 if there is none).
last_upgrade_line() {
    local n
    n=$(grep -n 'starting full system upgrade' "$PACLOG" | tail -1 | cut -d: -f1)
    echo "${n:-1}"
}

log_since() { tail -n +"$1" "$PACLOG"; }

# Package messages and warnings, without the routine build chatter.
package_messages() {
    log_since "$1" | grep -E '\[ALPM-SCRIPTLET\]|\[ALPM\] (warning|error)' |
        sed -E 's/^\[[^]]*\] \[(ALPM-SCRIPTLET|ALPM)\] //' |
        grep -vE '^(==> (dkms|depmod|Building|Using|Starting|Creating|Generating)|  -> |  [a-z]{2}_[A-Z]{2}|Generating|Generation|Rebuilding)' |
        grep -v '^[[:space:]]*$'
}

check_transaction() {
    local state
    state=$(log_since "$1" | grep -oE '\[ALPM\] transaction (started|completed|failed|interrupted)' | tail -1)
    case $state in
        *started|*failed|*interrupted)
            bad "The last package transaction did not finish (power cut or closed terminal?)" ;;
        *) ok "Last package transaction finished" ;;
    esac
    if log_since "$1" | grep -q '==> ERROR'; then
        bad "A package hook reported ==> ERROR (see package messages)"
    fi
    if [[ -e /var/lib/pacman/db.lck ]] && ! pgrep -x pacman >/dev/null; then
        warn "/var/lib/pacman/db.lck is left over with no pacman running"
    fi
}

check_kernel() {
    local dir kver found=0 dkms_out nv
    dkms_out=${DKMS_STATUS-$(dkms status 2>/dev/null)}
    nv=$(pacman -Q nvidia-utils 2>/dev/null | awk '{sub(/-[^-]*$/, "", $2); print $2}')
    for dir in "$MODDIR"/*/; do
        [[ $(cat "$dir/pkgbase" 2>/dev/null) == linux ]] || continue
        found=1
        kver=$(basename "$dir")
        if cmp -s "$dir/vmlinuz" "$BOOTDIR/vmlinuz-linux"; then
            ok "/boot holds kernel $kver"
        else
            bad "/boot/vmlinuz-linux is not the installed kernel $kver (is /boot mounted?)"
        fi
        if [[ -s $BOOTDIR/initramfs-linux.img &&
              ! $BOOTDIR/initramfs-linux.img -ot $BOOTDIR/vmlinuz-linux ]]; then
            ok "initramfs was built for it"
        else
            bad "initramfs is missing or older than the kernel: sudo mkinitcpio -P"
        fi
        if grep -qE "^nvidia/${nv}, ${kver}, .*: installed" <<<"$dkms_out"; then
            ok "NVIDIA module $nv built for $kver"
        else
            bad "NVIDIA module $nv is NOT built for $kver: sudo dkms autoinstall -k $kver"
        fi
        [[ $kver == "$(uname -r)" ]] || warn "Running kernel is older: reboot soon (new USB devices etc. may not load)"
    done
    ((found)) || bad "No installed 'linux' kernel found under $MODDIR"
}

# Files of the packages held back by IgnorePkg: these are the ones a newer
# library can break, because they are not rebuilt with it.
pinned_files() {
    if [[ -n ${PINNED_FILES-} ]]; then
        printf '%s\n' $PINNED_FILES
        return
    fi
    local p
    for p in $(pacman-conf IgnorePkg); do
        pacman -Qlq "$p" 2>/dev/null
    done | grep -E '^/usr/(bin|lib)/[^/]*[^/]$' | grep -E '/bin/|\.so'
}

check_libraries() {
    local f missing broken=0
    while IFS= read -r f; do
        [[ -f $f ]] || continue
        missing=$(ldd "$f" 2>/dev/null | awk '/not found/ {print $1}' | sort -u | tr '\n' ' ')
        if [[ -n $missing ]]; then
            bad "$f is missing: $missing"
            broken=1
        fi
    done < <(pinned_files)
    ((broken)) || ok "Pinned Hyprland packages find all their libraries"
}

check_hyprland_config() {
    local out
    if out=$(timeout 30 Hyprland --verify-config -c "$HYPR_CONF" 2>&1) &&
       grep -q '^config ok' <<<"$out"; then
        ok "Hyprland $(pacman -Q hyprland 2>/dev/null | awk '{print $2}') accepts your config"
    else
        bad "Hyprland does NOT accept $HYPR_CONF:"
        grep -v '^[[:space:]]*$' <<<"$out" | tail -n 3 | sed 's/^/      /'
    fi
}

check_leftovers() {
    local units new
    units=$( { systemctl --failed --no-legend --plain
               systemctl --user --failed --no-legend --plain; } 2>/dev/null | awk '{print $1}' | tr '\n' ' ')
    if [[ -n ${units// /} ]]; then warn "Failed units: $units"; else ok "No failed units"; fi
    new=$(pacdiff -o 2>/dev/null | tr '\n' ' ')
    [[ -z $new ]] || warn "Config files waiting to be merged (not urgent): $new"
}

# All checks on the installed system. $1 = pacman.log line to look from.
run_checks() {
    local since=${1:-$(last_upgrade_line)}
    head_ "Checking the installed system"
    check_transaction "$since"
    check_kernel
    check_libraries
    check_hyprland_config
    check_leftovers
}

# The newest Hyprland log of this boot, and which config file it loaded.
hypr_log() {
    ls -t "${XDG_RUNTIME_DIR:-/run/user/$UID}"/hypr/*/hyprland.log 2>/dev/null | head -1
}

loaded_config() {
    local log=${1:-$(hypr_log)}
    [[ -n $log ]] && grep -a -m1 'Regular config at' "$log" | sed 's/.*Regular config at //'
}
