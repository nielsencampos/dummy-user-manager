"""
Chart Tests

What the Helm chart renders for each choice: the API, the database, where it runs, the MCP server
and a copy between databases. `helm template` only renders, so no cluster is needed; what depends on
one (`lookup`) is tried by hand, in a cluster. CI runs them in the `helm` job, with the pinned Helm.
"""

from __future__ import annotations

from base64 import b64decode
from collections.abc import Iterator
from itertools import product
from pathlib import Path
from shutil import which
from subprocess import CompletedProcess, run
from typing import Any, Final

from pytest import mark
from yaml import safe_load_all

pytestmark = mark.skipif(which("helm") is None, reason="Helm is not installed")

CHART: Final[str] = str(Path(__file__).parents[1] / "charts/dummy-user-manager")
IMAGE: Final[str] = "ghcr.io/example/dummy-user-manager"
PORTS: Final[dict[str, int]] = {"postgresql": 5432, "mysql": 3306}
OTHER: Final[dict[str, str]] = {"postgresql": "mysql", "mysql": "postgresql"}
EXTERNAL: Final[tuple[str, ...]] = (
    "database.mode=external",
    "externalDatabase.existingSecret=dummy-url",
    "externalDatabase.tls.existingSecret=dummy-ca",
    "externalDatabase.cidrs={10.0.0.5/32,fd00::5/128}",
)
MODES: Final[dict[str, tuple[str, ...]]] = {"local": (), "external": EXTERNAL}
COPIES: Final[dict[str, tuple[str, ...]]] = {
    "local": ("replicaCount=0", "copyFrom.mode=local"),
    "external": (
        "replicaCount=0",
        "copyFrom.mode=external",
        "copyFrom.existingSecret=dummy-old-url",
        "copyFrom.tls.existingSecret=dummy-old-ca",
        "copyFrom.cidrs={10.0.0.6/32}",
    ),
}
# Every API, database and place, with the MCP server on, and then with a copy from each place.
CHOICES: Final[list[tuple[str, ...]]] = [
    (f"api.implementation={api}", f"database.engine={database}", "mcp.enabled=true", *mode, *copy)
    for api, database, mode, copy in product(
        ("python", "go"), PORTS, MODES.values(), ((), *COPIES.values())
    )
]

type Object = dict[str, Any]


def helm(command: str, *values: str) -> CompletedProcess[str]:
    """
    Run a Helm command on the chart.

    Args:
        command (str): `template` or `lint --strict`.
        *values (str): The `--set` values, on top of the image.

    Returns:
        CompletedProcess[str]: The result.
    """
    # The namespace too: Helm would take it from the kubeconfig of whoever runs the tests.
    name: list[str] = ["dummy-user-manager", "-n", "users"] if command == "template" else []
    options: list[str] = [
        argument
        for value in (f"image.repository={IMAGE}", *values)
        for argument in ("--set", value)
    ]

    return run(["helm", *command.split(), *name, CHART, *options], capture_output=True, text=True)


def render(*values: str) -> dict[tuple[str, str], Object]:
    """
    Render the chart.

    Args:
        *values (str): The `--set` values.

    Returns:
        dict[tuple[str, str], Object]: The objects, by kind and name without the release's.
    """
    result: CompletedProcess[str] = helm("template", *values)

    assert result.returncode == 0, result.stderr

    return {
        (item["kind"], item["metadata"]["name"].removeprefix("dummy-user-manager")): item
        for item in safe_load_all(result.stdout)
        if item
    }


def pods(objects: dict[tuple[str, str], Object]) -> Iterator[tuple[str, Object]]:
    """
    Give every pod that the chart starts.

    Args:
        objects (dict[tuple[str, str], Object]): The rendered objects.

    Yields:
        tuple[str, Object]: The kind of its owner, and its template.
    """
    for (kind, _), item in objects.items():
        if kind in {"Deployment", "StatefulSet", "Job"}:
            yield kind, item["spec"]["template"]


def environment(container: Object) -> dict[str, Any]:
    """
    Return the variables that a container is given one by one.

    Args:
        container (Object): The container.

    Returns:
        dict[str, Any]: Their values, or where each one comes from.
    """
    return {item["name"]: item.get("value", item.get("valueFrom")) for item in container["env"]}


@mark.parametrize("values", CHOICES, ids=" ".join)
def test_every_choice(values: tuple[str, ...]) -> None:
    """
    Every choice passes the linter, and each pod keeps the rules: Pod Security "restricted" with a
    read-only root, no token of the cluster, no `latest`, limits, and no secret outside a Secret.

    Args:
        values (tuple[str, ...]): The choice.
    """
    assert helm("lint --strict", *values).returncode == 0

    objects: dict[tuple[str, str], Object] = render(*values)
    secrets: list[str] = [
        b64decode(value).decode()
        for (kind, _), item in objects.items()
        if kind == "Secret"
        for value in item["data"].values()
    ]
    rest: str = str([item for (kind, _), item in objects.items() if kind != "Secret"])

    assert secrets
    assert not [secret for secret in secrets if secret in rest]

    for _, template in pods(objects):
        spec: Object = template["spec"]

        assert spec["automountServiceAccountToken"] is False
        assert "serviceAccountName" not in spec
        assert spec["securityContext"]["runAsNonRoot"] is True
        assert spec["securityContext"]["seccompProfile"] == {"type": "RuntimeDefault"}

        for container in [*spec.get("initContainers", []), *spec["containers"]]:
            assert container["securityContext"] == {
                "allowPrivilegeEscalation": False,
                "readOnlyRootFilesystem": True,
                "capabilities": {"drop": ["ALL"]},
            }
            assert ":latest" not in container["image"]
            assert container["resources"]["limits"]["memory"]


@mark.parametrize("values", CHOICES, ids=" ".join)
def test_no_policy_allows_everything(values: tuple[str, ...]) -> None:
    """
    Every pod has a policy for both directions, every rule names its ports, and what goes out names
    where to. Only HTTPS goes to any address, never to a private one.

    Args:
        values (tuple[str, ...]): The choice.
    """
    objects: dict[tuple[str, str], Object] = render(*values)
    policies: list[Object] = [
        item["spec"] for (kind, _), item in objects.items() if kind == "NetworkPolicy"
    ]

    for _, template in pods(objects):
        labels: dict[str, str] = template["metadata"]["labels"]
        own: list[Object] = [
            policy
            for policy in policies
            if policy["podSelector"]["matchLabels"].items() <= labels.items()
        ]

        assert len(own) == 1
        assert own[0]["policyTypes"] == ["Ingress", "Egress"]

    for policy in policies:
        for rule in [*policy.get("ingress", []), *policy.get("egress", [])]:
            assert rule["ports"]

        for rule in policy.get("egress", []):
            for block in [to["ipBlock"] for to in rule["to"] if "ipBlock" in to]:
                if block["cidr"].endswith("/0"):
                    assert rule["ports"] == [{"protocol": "TCP", "port": 443}]
                    assert {"10.0.0.0/8", "fc00::/7"} & set(block["except"])


@mark.parametrize(
    ("api", "database", "mode"), list(product(("python", "go"), PORTS, MODES)), ids="-".join
)
def test_the_api_and_its_database(api: str, database: str, mode: str) -> None:
    """
    The API is the chosen image, the migrations are always the Python one, and both get the URL of
    the chosen database, which the policy lets them reach on its port.

    Args:
        api (str): `python` or `go`.
        database (str): `postgresql` or `mysql`.
        mode (str): `local` or `external`.
    """
    objects: dict[tuple[str, str], Object] = render(
        f"api.implementation={api}", f"database.engine={database}", *MODES[mode]
    )
    spec: Object = objects["Deployment", ""]["spec"]["template"]["spec"]
    migrate: Object = spec["initContainers"][0]
    container: Object = spec["containers"][0]

    assert migrate["image"].startswith(f"{IMAGE}:")
    assert container["image"].startswith(f"{IMAGE}{'-go' if api == 'go' else ''}:")
    assert ("command" in container) == (api == "python")
    assert ("GOMEMLIMIT" in environment(container)) == (api == "go")
    assert environment(container)["HOST"] == "::"

    for variables in (environment(migrate), environment(container)):
        if mode == "external":
            checked: set[str] = (
                {"MYSQL_SSL_CA"} if database == "mysql" else {"PGSSLMODE", "PGSSLROOTCERT"}
            )
            assert checked <= set(variables)
            assert variables["DATABASE_URL"]["secretKeyRef"]["name"] == "dummy-url"
        else:
            assert variables["DATABASE_URL"].startswith(f"{database}://dum:$(")
            assert f":{PORTS[database]}/" in variables["DATABASE_URL"]

    databases: list[str] = [name for kind, name in objects if kind == "StatefulSet"]
    local: list[str] = ["-mysql" if database == "mysql" else "-postgres"]

    assert databases == (local if mode == "local" else [])

    rule: Object = objects["NetworkPolicy", ""]["spec"]["egress"][1]

    assert rule["ports"] == [{"protocol": "TCP", "port": PORTS[database]}]

    if mode == "external":
        assert [to["ipBlock"]["cidr"] for to in rule["to"]] == ["10.0.0.5/32", "fd00::5/128"]
    else:
        template: Object = objects["StatefulSet", databases[0]]["spec"]["template"]

        assert rule["to"] == [{"podSelector": {"matchLabels": template["metadata"]["labels"]}}]


@mark.parametrize(("database", "source"), list(product(PORTS, COPIES)), ids="-".join)
def test_copy(database: str, source: str) -> None:
    """
    During a copy there is no API, the Job has both URLs, and both databases let it in.

    Args:
        database (str): The engine to copy to.
        source (str): Where the other one is.
    """
    objects: dict[tuple[str, str], Object] = render(f"database.engine={database}", *COPIES[source])
    steps: Object = objects["Job", "-copy-1"]["spec"]["template"]["spec"]
    copy: dict[str, Any] = environment(steps["containers"][0])
    policy: Object = objects["NetworkPolicy", "-copy"]["spec"]

    assert objects["Deployment", ""]["spec"]["replicas"] == 0
    assert steps["initContainers"][0]["command"] == ["/app/.venv/bin/migrate"]
    assert steps["containers"][0]["command"] == ["/app/.venv/bin/migrate-db"]
    assert "SOURCE_DATABASE_URL" not in environment(steps["initContainers"][0])
    assert copy["DATABASE_URL"].startswith(f"{database}://")
    assert "ingress" not in policy
    assert [rule["ports"][0]["port"] for rule in policy["egress"][1:]] == [
        PORTS[database],
        PORTS[OTHER[database]],
    ]

    databases: list[str] = [name for kind, name in objects if kind == "StatefulSet"]

    assert len(databases) == (2 if source == "local" else 1)

    for name in databases:
        clients: list[Object] = objects["NetworkPolicy", name]["spec"]["ingress"][0]["from"]

        assert [
            client["podSelector"]["matchLabels"]["app.kubernetes.io/component"]
            for client in clients
        ] == ["api", "copy"]

    if source == "external":
        assert copy["SOURCE_DATABASE_URL"]["secretKeyRef"]["name"] == "dummy-old-url"
    else:
        assert copy["SOURCE_DATABASE_URL"].startswith(f"{OTHER[database]}://")


def test_what_cannot_change_since_3_0() -> None:
    """
    Kubernetes refuses a change of these fields, so an install of 3.x could not be upgraded. And the
    names of the Secrets and of the Service are where its data and its clients are.
    """
    objects: dict[tuple[str, str], Object] = render()
    labels: dict[str, str] = {
        "app.kubernetes.io/name": "dummy-user-manager",
        "app.kubernetes.io/instance": "dummy-user-manager",
    }
    api: dict[str, str] = labels | {"app.kubernetes.io/component": "api"}
    database: dict[str, str] = labels | {"app.kubernetes.io/component": "database"}
    postgresql: Object = objects["StatefulSet", "-postgres"]["spec"]

    assert objects["Deployment", ""]["spec"]["selector"] == {"matchLabels": api}
    assert objects["Service", ""]["spec"]["selector"] == api
    assert postgresql["selector"] == {"matchLabels": database}
    assert postgresql["serviceName"] == "dummy-user-manager-postgres"
    assert postgresql["volumeClaimTemplates"] == [
        {
            "metadata": {"name": "data", "labels": database},
            "spec": {
                "accessModes": ["ReadWriteOnce"],
                "resources": {"requests": {"storage": "1Gi"}},
            },
        }
    ]
    assert set(objects["Secret", ""]["data"]) == {"JWT_SECRET_KEY"}
    assert set(objects["Secret", "-postgres"]["data"]) == {"postgres-password"}
    assert {kind for kind, _ in objects} == {
        *("ConfigMap", "Deployment", "NetworkPolicy", "PodDisruptionBudget", "Secret", "Service"),
        "StatefulSet",
    }


@mark.parametrize("database", list(PORTS))
def test_an_upgrade_does_not_restart_the_database(database: str) -> None:
    """
    The version of the chart is not in the database's pod, which would restart on every upgrade.

    Args:
        database (str): `postgresql` or `mysql`.
    """
    objects: dict[tuple[str, str], Object] = render(f"database.engine={database}")
    template: Object = next(template for kind, template in pods(objects) if kind == "StatefulSet")

    assert set(template["metadata"]["labels"]) == {
        "app.kubernetes.io/name",
        "app.kubernetes.io/instance",
        "app.kubernetes.io/component",
    }


def test_images() -> None:
    """
    One repository and one tag give the three images, so the published chart needs no other value;
    and each one can be somewhere else, or pinned by content.
    """
    digest: str = "sha256:" + "a" * 64
    choice: tuple[str, ...] = ("api.implementation=go", "mcp.enabled=true", "image.tag=1.2.3")

    def images(*values: str) -> list[str]:
        """
        List the images of this project in the two Deployments.

        Args:
            *values (str): More `--set` values.

        Returns:
            list[str]: The migrations', the API's and the MCP server's.
        """
        objects: dict[tuple[str, str], Object] = render(*choice, *values)
        api: Object = objects["Deployment", ""]["spec"]["template"]["spec"]
        mcp: Object = objects["Deployment", "-mcp"]["spec"]["template"]["spec"]

        return [
            container["image"]
            for container in (*api["initContainers"], *api["containers"], *mcp["containers"])
        ]

    assert images() == [f"{IMAGE}:1.2.3", f"{IMAGE}-go:1.2.3", f"{IMAGE}-mcp:1.2.3"]
    assert images(
        f"image.digest={digest}",
        "api.goImage.repository=example.com/go",
        "api.goImage.tag=4.0.0",
        f"mcp.image.digest={digest}",
    ) == [f"{IMAGE}:1.2.3@{digest}", "example.com/go:4.0.0", f"{IMAGE}-mcp:1.2.3@{digest}"]


def test_mcp_settings() -> None:
    """
    The MCP server is off by default. On, it goes to the API's Service, answers by the names of its
    own and the ones it was given, and has no token and no database.
    """
    assert not [name for _, name in render() if "mcp" in name]

    objects: dict[tuple[str, str], Object] = render(
        "mcp.enabled=true", "mcp.allowedHosts={mcp.example.com}", "service.port=8080"
    )
    container: Object = objects["Deployment", "-mcp"]["spec"]["template"]["spec"]["containers"][0]
    variables: dict[str, Any] = environment(container)

    assert variables["DUM_API_URL"] == "http://dummy-user-manager.users.svc:8080"
    assert variables["DUM_MCP_ALLOWED_HOSTS"].split(",") == [
        "dummy-user-manager-mcp",
        "dummy-user-manager-mcp.users",
        "dummy-user-manager-mcp.users.svc",
        "dummy-user-manager-mcp.users.svc.cluster.local",
        "mcp.example.com",
    ]
    assert not {"DUM_API_TOKEN", "DATABASE_URL"} & set(variables)
    assert "envFrom" not in container
    assert set(objects["Secret", "-mcp"]["data"]) == {"DUM_MCP_STATE_KEY"}
    assert ("Secret", "-mcp") not in render("mcp.enabled=true", "mcp.existingSecret=mine")


def test_service_account() -> None:
    """
    The chart makes an account for every pod, or uses the one it is told; by default, neither.
    """
    made: dict[tuple[str, str], Object] = render(
        "serviceAccount.create=true", "serviceAccount.annotations.team=users", "mcp.enabled=true"
    )
    used: dict[tuple[str, str], Object] = render("serviceAccount.name=mine")

    assert made["ServiceAccount", ""]["metadata"]["annotations"] == {"team": "users"}
    assert {pod["spec"]["serviceAccountName"] for _, pod in pods(made)} == {"dummy-user-manager"}
    assert {pod["spec"]["serviceAccountName"] for _, pod in pods(used)} == {"mine"}
    assert "ServiceAccount" not in {kind for kind, _ in used}


def test_port_of_an_external_database() -> None:
    """
    A port that was set wins over the engine's, as one from 3.x does.
    """
    for port, expected in (("", 3306), ("5432", 5432), ("13306", 13306)):
        objects: dict[tuple[str, str], Object] = render(
            "database.engine=mysql", *EXTERNAL, f"externalDatabase.port={port}"
        )

        assert objects["NetworkPolicy", ""]["spec"]["egress"][1]["ports"][0]["port"] == expected


@mark.parametrize(
    ("values", "message"),
    [
        (("image.repository=",), "image.repository is required"),
        (("image.tag=latest",), "never latest"),
        (("mcp.enabled=true", "mcp.image.tag=latest"), "never latest"),
        (("api.implementation=rust",), "api/implementation"),
        (("database.engine=mariadb",), "database/engine"),
        (("database.mode=external",), "externalDatabase/existingSecret"),
        (
            ("database.mode=external", "externalDatabase.existingSecret=dummy"),
            "needs externalDatabase.cidrs",
        ),
        (("copyFrom.mode=local",), "copyFrom needs the API stopped"),
        (("copyFrom.mode=external", "replicaCount=0"), "copyFrom/existingSecret"),
        (
            ("copyFrom.mode=external", "replicaCount=0", "copyFrom.existingSecret=dummy"),
            "needs copyFrom.cidrs",
        ),
        (("serviceAccount.annotations.team=users",), "serviceAccount.create=true"),
        (("mcp.allowedHosts={https://mcp.example.com}",), "mcp/allowedHosts"),
        (("api.goMemLimit=200Mi",), "api/goMemLimit"),
        (("networkPolicy.httpsExceptIPv6={10.0.0.0/8}",), "networkPolicy/httpsExceptIPv6"),
        # What --reuse-values gives an upgrade from 3.x
        (("api=null", "mcp=null", "copyFrom=null"), "--reset-then-reuse-values"),
    ],
    ids=lambda value: " ".join(value) if isinstance(value, tuple) else "",
)
def test_wrong_values_are_refused(values: tuple[str, ...], message: str) -> None:
    """
    A wrong choice stops the install, with a message that says what to change.

    Args:
        values (tuple[str, ...]): The values.
        message (str): A part of the message.
    """
    result: CompletedProcess[str] = helm("template", *values)

    assert result.returncode != 0
    assert message in result.stderr
