"""
TLS for the Tests

Database servers with a certificate that a test CA signed for `localhost`, for the tests and for the
QA. Everything is made on the spot: no certificate nor key is in the repository.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    EllipticCurvePrivateKey,
    generate_private_key,
)
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from testcontainers.community.mysql import MySqlContainer
from testcontainers.community.postgres import PostgresContainer

# PostgreSQL refuses a key that others can read, so it takes a copy of its own, on its first boot.
# The last line leaves no way in over the network without TLS.
POSTGRES_SETUP: Final[str] = """
install -m 600 /tls/server-key.pem "$PGDATA/server.key"
install -m 600 /tls/server.pem "$PGDATA/server.crt"
echo 'ssl = on' >> "$PGDATA/postgresql.conf"
sed -i 's/^host /hostssl /' "$PGDATA/pg_hba.conf"
"""


def issue_certificate(
    directory: Path, name: str, issuer: tuple[x509.Certificate, EllipticCurvePrivateKey] | None
) -> tuple[x509.Certificate, EllipticCurvePrivateKey]:
    """
    Write a certificate and its key.

    Args:
        directory (Path): Where to write `{name}.pem` and `{name}-key.pem`.
        name (str): The file name, and the name in the certificate.
        issuer (tuple[x509.Certificate, EllipticCurvePrivateKey] | None): The CA that signs it; None
            for a CA of its own.

    Returns:
        tuple[x509.Certificate, EllipticCurvePrivateKey]: The certificate and the key.
    """
    key: EllipticCurvePrivateKey = generate_private_key(SECP256R1())
    subject: x509.Name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now: datetime = datetime.now(UTC)
    builder: x509.CertificateBuilder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer[0].subject if issuer else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True)
    )

    if issuer is not None:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )

    certificate: x509.Certificate = builder.sign(issuer[1] if issuer else key, SHA256())

    (directory / f"{name}.pem").write_bytes(certificate.public_bytes(Encoding.PEM))
    (directory / f"{name}-key.pem").write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )

    return certificate, key


def issue_certificates(directory: Path) -> None:
    """
    Write the server's certificate and its CA (`ca.pem`), and a CA that signed nothing
    (`other.pem`).

    Args:
        directory (Path): Where to write them.
    """
    issue_certificate(directory, "server", issue_certificate(directory, "ca", None))
    issue_certificate(directory, "other", None)
    (directory / "postgres.sh").write_text(POSTGRES_SETUP)
    directory.chmod(0o755)  # the server is another user in its container


def require_tls(container: MySqlContainer | PostgresContainer, certificates: Path) -> None:
    """
    Give a server the test certificate, and make it refuse a connection without TLS.

    Args:
        container (MySqlContainer | PostgresContainer): The server, not started yet.
        certificates (Path): The directory of `issue_certificates()`.
    """
    container.with_volume_mapping(str(certificates), "/tls", "ro")

    if isinstance(container, PostgresContainer):
        container.with_volume_mapping(
            str(certificates / "postgres.sh"), "/docker-entrypoint-initdb.d/tls.sh", "ro"
        )
    else:
        container.with_command(
            "--ssl-ca=/tls/ca.pem --ssl-cert=/tls/server.pem --ssl-key=/tls/server-key.pem "
            "--require-secure-transport=ON"
        )


def checked_by(engine: str, ca: Path) -> dict[str, str]:
    """
    Return the settings with which an API checks the server's certificate and name.

    Args:
        engine (str): `postgresql` or `mysql`.
        ca (Path): The CA to trust.

    Returns:
        dict[str, str]: The environment variables.
    """
    if engine == "mysql":
        return {"MYSQL_SSL_CA": str(ca)}

    return {"PGSSLMODE": "verify-full", "PGSSLROOTCERT": str(ca)}
