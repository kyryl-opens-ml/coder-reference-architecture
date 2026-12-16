#!/bin/sh
# Start the Coder server.
#
# Before that, when CODER_BOOTSTRAP_OWNER_PASSWORD is set, make sure an owner
# account with that login exists. This is the way back in when the owner's
# password is lost and there is no shell in the container: set the three
# variables, deploy once, sign in, then remove them.
#
#   CODER_BOOTSTRAP_OWNER_USERNAME   default: owner
#   CODER_BOOTSTRAP_OWNER_EMAIL      required with the password
#   CODER_BOOTSTRAP_OWNER_PASSWORD   the switch: unset means this step is skipped
#
# It needs a database that Coder has already migrated, so it does nothing
# useful on the very first start of a new deployment. There, create the first
# user from a laptop (see docs/deploy.md).
#
# The command's own output is not printed: this service's logs may be public.
set -eu

if [ -n "${CODER_BOOTSTRAP_OWNER_PASSWORD:-}" ]; then
  username="${CODER_BOOTSTRAP_OWNER_USERNAME:-owner}"
  if [ -z "${CODER_BOOTSTRAP_OWNER_EMAIL:-}" ]; then
    echo "owner bootstrap: skipped, CODER_BOOTSTRAP_OWNER_EMAIL is not set"
  else
    status=0
    CODER_USERNAME="$username" \
      CODER_EMAIL="$CODER_BOOTSTRAP_OWNER_EMAIL" \
      CODER_PASSWORD="$CODER_BOOTSTRAP_OWNER_PASSWORD" \
      coder server create-admin-user > /dev/null 2>&1 || status=$?
    if [ "$status" -eq 0 ]; then
      echo "owner bootstrap: created the owner account '$username'"
    else
      echo "owner bootstrap: nothing created (exit $status: '$username' exists already, or the database is new)"
    fi
  fi
fi

# The server hands its environment to the provisioner, and so to every script a
# template runs. The bootstrap login is not theirs to read.
unset CODER_BOOTSTRAP_OWNER_USERNAME CODER_BOOTSTRAP_OWNER_EMAIL CODER_BOOTSTRAP_OWNER_PASSWORD

exec coder server "$@"
