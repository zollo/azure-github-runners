# Runs as root through cloud-init on first boot. bootstrap.py puts the GHR_*
# variables above this line, so nothing in this file is templated.

set -Eeuo pipefail
umask 022

RUNNER_HOME=/opt/actions-runner

exec > >(tee -a /var/log/ghr-bootstrap.log) 2>&1

finish() {
  local code=$?
  if [[ $code -ne 0 ]]; then
    echo "ERROR: runner bootstrap failed with exit code $code"
  fi
  # A VM without an identity can't delete itself. Powering off tells the
  # control plane that it is finished.
  if [[ $GHR_EPHEMERAL == true || $code -ne 0 ]]; then
    echo "Powering off"
    sync
    shutdown -h now || true
  fi
}
trap finish EXIT

# Remove the readable copies of the custom data, which holds the registration.
rm -f /var/lib/cloud/instance/user-data.txt* \
  /var/lib/cloud/instance/scripts/part-* \
  /var/lib/waagent/CustomData /var/lib/waagent/ovf-env.xml

retry() {
  local attempt
  for attempt in 1 2 3 4 5; do
    "$@" && return 0
    echo "Attempt $attempt failed: $1"
    sleep $((attempt * 3))
  done
  return 1
}

apt_install() {
  export DEBIAN_FRONTEND=noninteractive
  retry apt-get -o DPkg::Lock::Timeout=300 update -q
  retry apt-get -o DPkg::Lock::Timeout=300 install -yq --no-install-recommends "$@"
}

run_script() {
  local name=$1 content=$2
  [[ -n $content ]] || return 0
  echo "Running $name"
  printf '%s\n' "$content" >"/run/ghr-$name"
  bash -e "/run/ghr-$name"
}

run_script pre-install "$GHR_PRE_INSTALL"

missing=()
for tool in curl git jq tar unzip sudo; do
  command -v "$tool" >/dev/null || missing+=("$tool")
done
if [[ $GHR_INSTALL_DOCKER == true ]] && ! command -v docker >/dev/null; then
  missing+=(docker.io docker-buildx docker-compose-v2)
fi
if ((${#missing[@]})); then
  apt_install ca-certificates "${missing[@]}"
fi

if ! id "$GHR_RUN_AS" &>/dev/null; then
  useradd --create-home --shell /bin/bash "$GHR_RUN_AS"
fi
if getent group docker >/dev/null; then
  usermod -aG docker "$GHR_RUN_AS"
fi
if [[ $GHR_RUN_AS != root ]]; then
  echo "$GHR_RUN_AS ALL=(ALL) NOPASSWD:ALL" >/etc/sudoers.d/90-ghr
  chmod 0440 /etc/sudoers.d/90-ghr
fi

mkdir -p "$RUNNER_HOME"
cd "$RUNNER_HOME"
if [[ ! -x run.sh ]]; then
  echo "Installing the runner from $GHR_DOWNLOAD_URL"
  auth=()
  if [[ -n $GHR_DOWNLOAD_TOKEN ]]; then
    auth=(-H "Authorization: Bearer $GHR_DOWNLOAD_TOKEN")
  fi
  retry curl -fsSL "${auth[@]}" -o /tmp/runner.tar.gz "$GHR_DOWNLOAD_URL"
  if [[ -n $GHR_DOWNLOAD_SHA256 ]]; then
    echo "$GHR_DOWNLOAD_SHA256  /tmp/runner.tar.gz" | sha256sum -c -
  fi
  tar xzf /tmp/runner.tar.gz
  rm /tmp/runner.tar.gz
  retry ./bin/installdependencies.sh
fi

run_script post-install "$GHR_POST_INSTALL"

touch .env
add_hook() {
  local variable=$1 file=$2 content=$3
  [[ -n $content ]] || return 0
  printf '%s\n' "$content" >"$file"
  chmod 0755 "$file"
  echo "$variable=$RUNNER_HOME/$file" >>.env
}
add_hook ACTIONS_RUNNER_HOOK_JOB_STARTED hook_job_started.sh "$GHR_HOOK_JOB_STARTED"
add_hook ACTIONS_RUNNER_HOOK_JOB_COMPLETED hook_job_completed.sh "$GHR_HOOK_JOB_COMPLETED"

chown -R "$GHR_RUN_AS" "$RUNNER_HOME"
if [[ $GHR_RUN_AS == root ]]; then
  export RUNNER_ALLOW_RUNASROOT=1
fi

# The runner reads its secrets from ACTIONS_RUNNER_INPUT_* and clears them, so
# they stay out of the process list.
if [[ $GHR_EPHEMERAL == true ]]; then
  export ACTIONS_RUNNER_INPUT_JITCONFIG=$GHR_REGISTRATION
  echo "Starting $GHR_NAME for one job"
  sudo -H --preserve-env=ACTIONS_RUNNER_INPUT_JITCONFIG,RUNNER_ALLOW_RUNASROOT \
    -u "$GHR_RUN_AS" -- ./run.sh
  echo "The runner has finished"
else
  export ACTIONS_RUNNER_INPUT_TOKEN=$GHR_REGISTRATION
  options=(--unattended --replace --no-default-labels --work _work
    --url "$GHR_URL" --name "$GHR_NAME" --labels "$GHR_LABELS")
  if [[ -n $GHR_RUNNER_GROUP ]]; then
    options+=(--runnergroup "$GHR_RUNNER_GROUP")
  fi
  sudo -H --preserve-env=ACTIONS_RUNNER_INPUT_TOKEN,RUNNER_ALLOW_RUNASROOT \
    -u "$GHR_RUN_AS" -- ./config.sh "${options[@]}"
  ./svc.sh install "$GHR_RUN_AS"
  ./svc.sh start
  echo "Started $GHR_NAME as a service"
fi
