"""Exercise the decision lifecycle using only synthetic data."""
import io
import tarfile

from core import ApprovalStore, Refused


def main():
    source = b"print('hello')\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as archive:
        entry = tarfile.TarInfo("app/main.py")
        entry.size = len(source)
        archive.addfile(entry, io.BytesIO(source))
    store = ApprovalStore(":memory:")
    try:
        request = store.stage("demo", "a" * 40, buf.getvalue())
        print(request["status"])
        args = request["id"], request["revision"], request["digest"], "approve"
        print(store.decide(*args))
        try:
            store.decide(*args)
        except Refused as exc:
            if str(exc) != "REQUEST_NOT_PENDING_OR_MISMATCH":
                raise
            print("replay refused")
        else:
            raise RuntimeError("decision replayed")
    finally:
        store.close()


if __name__ == "__main__":
    main()
