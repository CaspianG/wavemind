# Encrypted portable Brain backups

`python -m wavemind.brain.secure_archive` wraps one selected Brain's
authoritative `.wmb` archive in standard binary **age v1** encryption. The
result can leave the host without its recovery identity. This **does not encrypt
running or restored databases**, their journals, existing plaintext backups, or
the Brain credentials. It is not a full profile image. It also does not sign the
backup: anyone with a public recipient can create ciphertext for that recipient.
Keep backups in a trusted, access-controlled repository.

## Prepare storage and keys

- Provision the official `age` executable on a trusted absolute local PATH.
  `age-keygen` is needed for creating identities and for the integration test,
  not for routine backup/restore. There is no installer or plaintext fallback.
- **Provision scratch before running either command.** The underlying archive
  builder and validator need seekable files, including plaintext SQLite copies
  and a plaintext ZIP. Select a dedicated private directory on an encrypted
  volume or a RAM filesystem with protected swap. Do not select ordinary temp,
  a synced folder, or an unencrypted backup drive. Scratch has no default.
  On POSIX it must belong to the invoking user with no group/other permissions
  (e.g. `0700`); on Windows restrict the directory's inheritable ACL to the
  service account and trusted administrators. The tool does not verify volume
  encryption or Windows ACLs. Protect the restore profile, OS temp/swap and
  crash dumps as appropriate. Do not allow untrusted writers in selected paths.
- Use an existing local output directory outside the Brain profile. By default
  the unpublished ciphertext stays in private scratch. If the destination is
  on another filesystem, supply `--ciphertext-stage-dir`: an existing private
  directory **on the destination filesystem**, with the same ownership/mode
  or Windows ACL protections as scratch. Only ciphertext goes there. Never use
  an archive pickup/sync folder for private staging. There is no cross-volume
  copy fallback. POSIX publication requires hard-link and directory-fsync
  support. Allow space for plaintext snapshots and a complete ciphertext.
- On the recovery host, use `age-keygen -pq=false -o /keys/brain-recovery.agekey`
  with age 1.4 (on older releases that default to X25519, omit `-pq=false`) **with a
  new path** in protected storage. Obtain its public recipient with
  `age-keygen -y /keys/brain-recovery.agekey`. Copy only the `age1...` public
  string to the backup host and verify it through a trusted channel. Use native
  X25519 identities for this workflow, not passphrases, SSH, or plugins.
  The wrapper passes only explicitly selected identity paths to age and never
  searches for or reads age key material itself.

## Back Up

Examples use shell variables for the selected Brain ID and the **public**
recipient. Replace the example paths with your own local paths.

```sh
python -m wavemind.brain.secure_archive backup \
  --state-dir /srv/brain --token-file /keys/source-owner.token \
  --brain-id "$BRAIN_ID" --recipient "$RECIPIENT" \
  --scratch-dir /protected/brain-scratch --destination /backups/drill-001.wmb.age
```

Repeat `--recipient` for additional recovery recipients (up to 32); **any one**
of their identities can decrypt. No private age identity is needed for backup.
The Brain token is separate: the usual human owner, read/export and access
checks still apply. The snapshot retains the normal private-experience selection,
revocation scrubbing and warnings. It does not copy memberships or live auth.
The selected destination must not exist; a concurrent creator wins without
being overwritten. Brain takes its normal lock to build the authoritative
snapshot; encryption and ciphertext file sync then run without a database
writer lock. Immediately before publication, the wrapper checks the original
credential, current owner permissions and snapshot versions, including any
linked private database. A concurrent change can conservatively abort a
backup even when it affected a different Brain. Retry `snapshot_changed` with
a fresh snapshot; revoked credentials cannot publish. The age timeout is 15 minutes.

On POSIX the completed file is hard-linked under the new name and the destination
directory is synced before success. If that sync fails, `archive_durability_unknown`
means the file is visible but its name may not survive power loss: inspect it;
the wrapper does not remove or overwrite it. Windows uses a same-volume
write-through move without replacement or copy fallback, not POSIX directory fsync.

## Restore and Verify

Initialize a **separate, empty** profile using the normal Brain init command.
Keep the newly issued Brain owner token separate from the age recovery key.

```sh
python -m wavemind.brain.cli init \
  --state-dir /recovery/brain --owner-key-file /keys/new-owner.token
python -m wavemind.brain.secure_archive restore \
  --state-dir /recovery/brain --token-file /keys/new-owner.token \
  --archive /backups/drill-001.wmb.age --identity /keys/brain-recovery.agekey \
  --scratch-dir /protected/brain-scratch
```

Brain does not consume any decrypted bytes until age succeeds on the entire
file. A wrong identity or damaged ciphertext fails before archive installation.
Successful decryption still requires normal manifest, SQLite and lineage
validation and an empty target. Restore does not merge or replace a live Brain.
By default expect `current_history_verified: false` and previously active or
paused sources quarantined. Review the sources as the new owner before admitting
any. Only pass `--current-state-dir` to consult a *separate* current profile
where this same owner is authorized; the normal history proof, revocations and
tombstones govern activation. An age identity grants no Brain permissions.

Run a recovery drill on an isolated profile before relying on a backup:
match the returned Brain ID, inspect the warnings, and review a known citation
in quarantine. Keep an offline copy of a recovery identity. Losing every
matching identity makes the archive unrecoverable. Removing a recipient from
future backups does not revoke access to old ciphertext.

Temporary directories are removed on success and handled exceptions. Unlinking
is **not secure erasure**. After a kill, power loss or cleanup error, inspect the
protected scratch root and any separate ciphertext staging root for this
operation's `wmb-secure-*` directories. Remove only confirmed
abandoned operation directories; do not delete live database files or restore
markers. Follow normal Brain recovery for an interrupted installation.

For a reproducible local drill, run
`python -m pytest -q -rs tests/brain/test_secure_archive.py`. The real-tool
test generates disposable identities, checks independent decryption with age,
and exercises wrong-key, damaged-archive, quarantine and no-overwrite cases.
It explicitly skips when `age` or `age-keygen` is missing.
