"""Private CV filesystem storage (FR-71, FR-09, NFR-06)."""

import os
import stat
from uuid import uuid4

import pytest

from app.profiles.cv_storage import STORAGE_ID_FILENAME, LocalPrivateCvStorage

PDF_CONTENT = b"%PDF-1.7\nSynthetic storage fixture\n%%EOF"
OTHER_CONTENT = b"%PDF-1.7\nDifferent storage fixture\n%%EOF"


@pytest.fixture
def storage_root(tmp_path):
    return tmp_path / "private-cvs"


@pytest.fixture
def storage(storage_root):
    return LocalPrivateCvStorage(storage_root)


def test_creates_private_storage_directory(
    storage,
    storage_root,
):
    assert storage_root.is_dir()


def test_stores_and_reads_exact_file_content(
    storage,
    storage_root,
):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    assert storage.read(key) == PDF_CONTENT

    files = list(storage_root.iterdir())

    assert len(files) == 1
    assert files[0].name == f"{key.hex}.pdf"
    assert files[0].read_bytes() == PDF_CONTENT


def test_distinct_keys_store_independent_files(
    storage,
    storage_root,
):
    first = uuid4()
    second = uuid4()

    storage.store(first, PDF_CONTENT)
    storage.store(second, OTHER_CONTENT)

    assert storage.read(first) == PDF_CONTENT
    assert storage.read(second) == OTHER_CONTENT
    assert len(list(storage_root.iterdir())) == 2


def test_existing_file_cannot_be_overwritten(storage):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    with pytest.raises(FileExistsError):
        storage.store(key, OTHER_CONTENT)

    assert storage.read(key) == PDF_CONTENT


def test_read_missing_file_raises_file_not_found(storage):
    with pytest.raises(FileNotFoundError):
        storage.read(uuid4())


def test_delete_removes_actual_stored_file(
    storage,
    storage_root,
):
    key = uuid4()

    storage.store(key, PDF_CONTENT)
    storage.delete(key)

    assert list(storage_root.iterdir()) == []

    with pytest.raises(FileNotFoundError):
        storage.read(key)


def test_delete_is_idempotent(storage):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    storage.delete(key)
    storage.delete(key)
    storage.delete(uuid4())


def test_delete_does_not_affect_other_documents(storage):
    first = uuid4()
    second = uuid4()

    storage.store(first, PDF_CONTENT)
    storage.store(second, OTHER_CONTENT)

    storage.delete(first)

    with pytest.raises(FileNotFoundError):
        storage.read(first)

    assert storage.read(second) == OTHER_CONTENT


@pytest.mark.parametrize(
    "invalid_key",
    [
        "../outside",
        "../../private-cvs",
        "/absolute/path",
        r"C:\outside.pdf",
        "normal-filename.pdf",
        None,
    ],
)
def test_rejects_non_uuid_storage_keys(
    storage,
    storage_root,
    invalid_key,
):
    with pytest.raises(TypeError):
        storage.store(invalid_key, PDF_CONTENT)

    with pytest.raises(TypeError):
        storage.read(invalid_key)

    with pytest.raises(TypeError):
        storage.delete(invalid_key)

    assert list(storage_root.iterdir()) == []


def test_storage_does_not_depend_on_original_filename(
    storage,
    storage_root,
):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    assert [path.name for path in storage_root.iterdir()] == [f"{key.hex}.pdf"]


def test_files_remain_readable_after_storage_reinitialization(
    storage,
    storage_root,
):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    reopened = LocalPrivateCvStorage(storage_root)

    assert reopened.read(key) == PDF_CONTENT


def create_test_symlink(link, target, *, directory=False):
    """Create a link or skip when Windows denies the privilege."""
    try:
        link.symlink_to(
            target,
            target_is_directory=directory,
        )
    except NotImplementedError:
        pytest.skip("Symbolic links are not supported.")
    except OSError as err:
        if os.name == "nt" and (
            isinstance(err, PermissionError) or getattr(err, "winerror", None) == 1314
        ):
            pytest.skip("Windows symbolic-link privilege is unavailable.")
        raise


def test_rejects_symbolic_link_storage_root(tmp_path):
    target = tmp_path / "actual-directory"
    target.mkdir()

    link = tmp_path / "linked-directory"

    create_test_symlink(
        link,
        target,
        directory=True,
    )

    with pytest.raises(ValueError):
        LocalPrivateCvStorage(link)


def test_store_does_not_overwrite_symbolic_link_target(
    storage,
    storage_root,
    tmp_path,
):
    target = tmp_path / "outside.pdf"
    target.write_bytes(OTHER_CONTENT)

    key = uuid4()
    link = storage_root / f"{key.hex}.pdf"

    create_test_symlink(link, target)

    with pytest.raises(FileExistsError):
        storage.store(key, PDF_CONTENT)

    assert target.read_bytes() == OTHER_CONTENT
    assert link.is_symlink()


def test_read_rejects_symbolic_link(
    storage,
    storage_root,
    tmp_path,
):
    target = tmp_path / "outside.pdf"
    target.write_bytes(OTHER_CONTENT)

    key = uuid4()
    link = storage_root / f"{key.hex}.pdf"

    create_test_symlink(link, target)

    with pytest.raises(PermissionError):
        storage.read(key)

    assert target.read_bytes() == OTHER_CONTENT


def test_delete_symbolic_link_preserves_target(
    storage,
    storage_root,
    tmp_path,
):
    target = tmp_path / "outside.pdf"
    target.write_bytes(OTHER_CONTENT)

    key = uuid4()
    link = storage_root / f"{key.hex}.pdf"

    create_test_symlink(link, target)

    storage.delete(key)

    assert not link.is_symlink()
    assert not link.exists()
    assert target.read_bytes() == OTHER_CONTENT


def test_failed_file_sync_removes_incomplete_upload(
    storage,
    storage_root,
    monkeypatch,
):
    key = uuid4()

    def fail_sync(_descriptor):
        raise OSError("Simulated disk failure")

    with monkeypatch.context() as patch:
        patch.setattr(os, "fsync", fail_sync)

        with pytest.raises(
            OSError,
            match="Simulated disk failure",
        ):
            storage.store(key, PDF_CONTENT)

    assert list(storage_root.iterdir()) == []

    # A failed write must not prevent a subsequent retry.
    storage.store(key, PDF_CONTENT)

    assert storage.read(key) == PDF_CONTENT


@pytest.mark.skipif(
    os.name != "posix",
    reason="POSIX permissions do not apply to Windows ACLs",
)
def test_new_storage_has_private_posix_permissions(
    storage,
    storage_root,
):
    key = uuid4()

    storage.store(key, PDF_CONTENT)

    directory_mode = stat.S_IMODE(storage_root.stat().st_mode)

    file_mode = stat.S_IMODE((storage_root / f"{key.hex}.pdf").stat().st_mode)

    assert directory_mode & 0o077 == 0
    assert file_mode & 0o077 == 0


@pytest.mark.parametrize(
    "replace_root",
    [False, True],
)
def test_cleanup_rejects_missing_or_replaced_storage_root(
    storage,
    storage_root,
    replace_root,
):
    key = uuid4()

    storage.store(
        key,
        PDF_CONTENT,
    )

    original_root = storage_root.with_name(
        "disconnected-private-cvs",
    )

    # Simulate the originally configured storage becoming
    # unavailable at its expected filesystem path.
    storage_root.rename(original_root)

    if replace_root:
        # A different, empty directory occupies the same path.
        storage_root.mkdir(mode=0o700)

    # Absence in the wrong storage directory must not be
    # interpreted as successful deletion.
    with pytest.raises(OSError):
        storage.delete(key)

    assert (original_root / f"{key.hex}.pdf").read_bytes() == PDF_CONTENT


@pytest.mark.parametrize("replace_root", [False, True])
@pytest.mark.parametrize("operation", ["store", "read"])
def test_storage_operations_reject_changed_root(storage, storage_root, replace_root, operation):
    key = uuid4()
    storage.store(key, PDF_CONTENT)
    original_root = storage_root.with_name("disconnected-private-cvs")
    storage_root.rename(original_root)
    if replace_root:
        storage_root.mkdir()
    with pytest.raises(OSError) as exc:
        if operation == "store":
            storage.store(uuid4(), OTHER_CONTENT)
        else:
            storage.read(key)
    assert not isinstance(exc.value, FileNotFoundError)
    assert (original_root / f"{key.hex}.pdf").read_bytes() == PDF_CONTENT
    if replace_root:
        assert list(storage_root.iterdir()) == []


def test_restored_original_storage_can_complete_cleanup(storage, storage_root):
    key = uuid4()
    storage.store(key, PDF_CONTENT)
    original_root = storage_root.with_name("disconnected-private-cvs")
    storage_root.rename(original_root)
    with pytest.raises(OSError) as exc:
        storage.delete(key)
    assert not isinstance(exc.value, FileNotFoundError)
    original_root.rename(storage_root)
    storage.delete(key)
    storage.delete(key)
    assert list(storage_root.iterdir()) == []


@pytest.fixture
def provisioned_storage(tmp_path):
    root = tmp_path / "bound-private-cvs"
    root.mkdir(mode=0o700)
    identity = uuid4()
    marker = root / STORAGE_ID_FILENAME
    marker.write_bytes(str(identity).encode("ascii"))
    return root, identity, marker


def test_persistent_storage_identity_survives_reinitialization(provisioned_storage):
    root, identity, marker = provisioned_storage
    first = LocalPrivateCvStorage(root, expected_storage_id=identity)
    key = uuid4()
    first.store(key, PDF_CONTENT)
    second = LocalPrivateCvStorage(root, expected_storage_id=identity)
    assert second.read(key) == PDF_CONTENT
    second.delete(key)
    second.delete(key)
    assert marker.read_bytes() == str(identity).encode("ascii")
    assert list(root.glob("*.pdf")) == []


@pytest.mark.parametrize(
    "state", ["missing_root", "missing_marker", "wrong", "malformed", "oversized", "directory"]
)
def test_persistent_storage_identity_rejects_invalid_volume(provisioned_storage, state):
    root, identity, marker = provisioned_storage
    if state == "missing_root":
        marker.unlink()
        root.rmdir()
    elif state == "missing_marker":
        marker.unlink()
    elif state == "wrong":
        marker.write_bytes(str(uuid4()).encode("ascii"))
    elif state == "malformed":
        marker.write_bytes(b"not a UUID")
    elif state == "oversized":
        marker.write_bytes(str(identity).encode("ascii") + b"\n" + b"x" * 10000)
    else:
        marker.unlink()
        marker.mkdir()
    with pytest.raises((OSError, ValueError)):
        LocalPrivateCvStorage(root, expected_storage_id=identity)
    if state == "missing_root":
        assert not root.exists()
    if state == "missing_marker":
        assert not marker.exists()


@pytest.mark.parametrize("state", ["missing", "wrong"])
@pytest.mark.parametrize("operation", ["store", "read", "delete"])
def test_persistent_storage_identity_rechecked_for_operations(
    provisioned_storage, state, operation
):
    root, identity, marker = provisioned_storage
    storage = LocalPrivateCvStorage(root, expected_storage_id=identity)
    key = uuid4()
    storage.store(key, PDF_CONTENT)
    if state == "missing":
        marker.unlink()
    else:
        marker.write_bytes(str(uuid4()).encode("ascii"))
    with pytest.raises(OSError) as error:
        if operation == "store":
            storage.store(uuid4(), OTHER_CONTENT)
        elif operation == "read":
            storage.read(key)
        else:
            storage.delete(key)
    assert not isinstance(error.value, FileNotFoundError)
    assert (root / f"{key.hex}.pdf").read_bytes() == PDF_CONTENT
    assert len(list(root.glob("*.pdf"))) == 1


def test_persistent_storage_identity_rejects_replaced_marker(provisioned_storage):
    root, identity, marker = provisioned_storage
    storage = LocalPrivateCvStorage(root, expected_storage_id=identity)
    key = uuid4()
    storage.store(key, PDF_CONTENT)
    marker.rename(root / "original-marker")
    marker.write_bytes(str(identity).encode("ascii"))
    with pytest.raises(OSError, match="marker identity"):
        storage.delete(key)
    assert (root / f"{key.hex}.pdf").read_bytes() == PDF_CONTENT


def test_persistent_storage_identity_rejects_symbolic_link_marker(provisioned_storage):
    root, identity, marker = provisioned_storage
    actual = root / "original-marker"
    marker.rename(actual)
    create_test_symlink(marker, actual)
    with pytest.raises(OSError):
        LocalPrivateCvStorage(root, expected_storage_id=identity)
