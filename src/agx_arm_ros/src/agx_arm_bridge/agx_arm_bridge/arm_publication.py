"""One-way import of the optional Nero producer diagnostics, with no ROS imports."""
from .arm_host_readonly import SourceEvidence


def ingest_publication(reader, publication, full):
    """Trusted host only. Call once per matching detached publication and snapshot.

    A producer pass has no proven sample clock. Preserve fault evidence but
    never promote transport timestamps, the legacy scalar or a zero word into
    proof of health. The receiver independently fences instance and sequence.
    On producer retirement the host must close its reader and tick its core.
    """
    if publication is None:
        reader.close()
        return False
    word = publication.raw_error
    # The SDK parser mutates a shared cache before writing its RX timestamp.
    # Preserve nonzero observations, even when the decoded flags disagree.
    # A zero cannot rule out a torn, repeated or never-populated cache entry.
    error = word if type(word) is int and 0 < word <= 65535 else None
    evidence = SourceEvidence(joint_names=publication.joint_names, raw_error=error)
    return reader.ingest(publication.instance, publication.seq, full,
                         status=publication.status, evidence=evidence)
