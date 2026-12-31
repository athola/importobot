# Key Rotation Guide

Rotating `IMPORTOBOT_ENCRYPTION_KEY` keeps encrypted credentials forward compatible with
policy updates or enterprise HSM requirements. Follow the steps below to rotate keys
safely.

1. **Install security extras** (cryptography + keyring support):
   ```bash
   pip install 'importobot[security]'
   ```

2. **Load the old key**. Export the current key one last time or configure access via
   the system keyring:
   ```bash
   export IMPORTOBOT_ENCRYPTION_KEY="$(cat /secure/location/current.key)"
   # or
   export IMPORTOBOT_KEYRING_SERVICE="importobot-ci"
   export IMPORTOBOT_KEYRING_USERNAME="automation"
   ```

3. **Rotate the credentials**. Create the manager for the old key first, and do
   not store the new key yet. Storing it replaces the old one, and without the
   old key the existing ciphertext cannot be decrypted.
   ```python
   from importobot.security import CredentialManager
   from importobot_enterprise.key_rotation import rotate_credentials

   old = CredentialManager()
   new_key = CredentialManager.generate_key()
   new = CredentialManager(key=new_key)
   rotated = rotate_credentials(existing_encrypted_items, old, new)
   ```

4. **Validate** that every rotated credential decrypts to the same text, and save
   the rotated ciphertext together with a backup of the old one:
   ```python
   for before, after in zip(existing_encrypted_items, rotated, strict=True):
       assert new.decrypt_credential(after) == old.decrypt_credential(before)
   ```

5. **Store the new key**. Keep a copy of the old key until step 6 is done:
   ```python
   CredentialManager.store_key_in_keyring(
       service="importobot-ci",
       username="automation",
       key=new_key,
       overwrite=True,  # replaces the old key
   )
   ```
   If you use `IMPORTOBOT_ENCRYPTION_KEY` or an HSM, put `new_key` there instead.

6. **Deploy**. Update the keyring or the environment key on every host, restart
   the Importobot processes, and then destroy the copy of the old key.

## Troubleshooting

- If rotation fails with `decryption failed`, the source manager does not have the
  old key. This happens when the new key was stored before the rotation: restore
  the old key from your copy and start again at step 3.
- For large credential inventories, process in batches and store the rotated
  ciphertext before replacing the old key.
- Always keep backups of ciphertexts until you confirm the new key works across all
  services consuming Importobot.

## Passphrases

A key can also be a passphrase longer than 32 bytes. Importobot derives the
encryption key from it with scrypt and a random salt, which it stores in front
of the ciphertext. Prefer a generated key where you can: deriving one takes a
fraction of a second for each manager.

## Credentials from 0.1.4

Data that 0.1.4 encrypted with a URL-safe Fernet key can be read. With any other
key, enter the credentials again and encrypt them anew: 0.1.4 used only the
first 32 bytes of a passphrase. Without a key, and with a key containing `+` or
`/`, as `openssl rand -base64 32` often produces, it only encoded the
credentials in base64. Treat credentials stored that way as exposed.
