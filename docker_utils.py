import logging
import re
import time

import docker

logger = logging.getLogger(__name__)

ABBA_CONTAINER = "audiobook-backend"
_DOMAIN_RE = re.compile(r'^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$')


def update_abba_hostname(hostname: str) -> None:
    """Recreate the ABBA container with a new ABB_HOSTNAME env var."""
    if not _DOMAIN_RE.match(hostname):
        raise ValueError(f"Domaine invalide : {hostname!r} (exemple valide : audiobookbay.lu)")
    client = docker.from_env()
    c = client.containers.get(ABBA_CONTAINER)
    attrs = c.attrs

    # Rebuild env with updated hostname
    env = [e for e in (attrs["Config"]["Env"] or []) if not e.startswith("ABB_HOSTNAME=")]
    env.append(f"ABB_HOSTNAME={hostname}")

    image = attrs["Config"]["Image"]
    hc = attrs["HostConfig"]
    networks = list(attrs["NetworkSettings"]["Networks"].keys())

    c.stop(timeout=10)
    c.remove()

    host_cfg = client.api.create_host_config(
        binds=hc.get("Binds") or [],
        port_bindings=hc.get("PortBindings") or {},
        restart_policy=hc.get("RestartPolicy") or {"Name": "unless-stopped"},
    )
    net_cfg = client.api.create_networking_config(
        {networks[0]: client.api.create_endpoint_config()} if networks else {}
    )

    resp = client.api.create_container(
        image=image,
        name=ABBA_CONTAINER,
        environment=env,
        host_config=host_cfg,
        networking_config=net_cfg,
    )
    client.api.start(resp["Id"])
    time.sleep(3)
    logger.info("ABBA redémarré avec ABB_HOSTNAME=%s", hostname)
