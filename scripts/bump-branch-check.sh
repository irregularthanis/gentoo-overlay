#!/usr/bin/env bash
# Usage: bump-branch-check.sh BRANCH [BASE]
#
# Whether a bump workflow may create or update its pull request branch.
# create-pull-request resets the branch to the workflow's own commit, so
# anything pushed to it by hand (a ported patch, a package's retirement) would
# be lost the next day. This looks at the commits BRANCH has that BASE (main)
# doesn't:
#
#   exit 0  the branch doesn't exist, or every commit on it was made by the
#           workflow (committer github-actions[bot]); "Update branch" merges
#           GitHub made bring nothing of their own and are allowed too
#   exit 1  someone else committed to it: the commits are printed, one per
#           line, and the branch should be left alone
#   exit 2  usage or git error
#
# Runs in the workflow's checkout, with the remote "origin".
set -euo pipefail

[[ $# -ge 1 && $# -le 2 ]] || { echo "usage: bump-branch-check.sh BRANCH [BASE]" >&2; exit 2; }
branch=$1 base=${2:-main}
bot="41898282+github-actions[bot]@users.noreply.github.com"
web="noreply@github.com"

fail() { echo "bump-branch-check.sh: $*" >&2; exit 2; }

rc=0
git ls-remote --exit-code --heads origin "refs/heads/$branch" >/dev/null || rc=$?
case $rc in
	0) ;;
	2) exit 0 ;;      # no such branch: the workflow creates it
	*) fail "git ls-remote failed (status $rc)" ;;
esac

# A shallow checkout (actions/checkout's default) has no merge base to
# compare against
if [[ $(git rev-parse --is-shallow-repository) == true ]]; then
	git fetch --quiet --no-tags --unshallow origin || fail "git fetch --unshallow failed"
fi
git fetch --quiet --no-tags origin \
	"+refs/heads/$base:refs/remotes/origin/$base" \
	"+refs/heads/$branch:refs/remotes/origin/$branch" || fail "git fetch failed"

# %ce committer email, %p parents; the subject last, as it may hold spaces
log=$(git log --format='%ce%x09%p%x09%h %an: %s' "origin/$base..origin/$branch") || fail "git log failed"
hand=()
while IFS=$'\t' read -r committer parents rest; do
	[[ -n $committer ]] || continue
	[[ $committer == "$bot" ]] && continue
	# A merge GitHub committed ("Update branch") only brings in the base
	[[ $committer == "$web" && $parents == *" "* ]] && continue
	hand+=("$rest")
done <<< "$log"

[[ ${#hand[@]} -eq 0 ]] && exit 0
printf '%s\n' "${hand[@]}"
exit 1
