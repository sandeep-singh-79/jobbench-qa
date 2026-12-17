import React, { useState } from "react";
import { Lock, Unlock } from "lucide-react";

export interface VaultStatus {
  initialized: boolean;
  unlocked: boolean;
  locked: boolean;
  keyring_slot_present: boolean;
  keyring_available: boolean;
  plaintext_legacy_count: number;
  plaintext_provider_key_count?: number;
  vault_file: string;
  portal_count?: number;
  provider_key_count?: number;
}

export const VaultStatusBadge: React.FC<{ vaultStatus: VaultStatus }> = ({ vaultStatus }) => (
  <span
    className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
      vaultStatus.locked
        ? "bg-rose-950 text-rose-300"
        : vaultStatus.unlocked
          ? "bg-emerald-950 text-emerald-300"
          : "bg-amber-950 text-amber-300"
    }`}
  >
    {vaultStatus.locked ? "LOCKED" : vaultStatus.unlocked ? "ENCRYPTED & UNLOCKED" : "UNINITIALIZED"}
  </span>
);

interface VaultControlPanelProps {
  vaultStatus: VaultStatus;
  busy: boolean;
  rememberInKeyring: boolean;
  onChangeRememberInKeyring: (checked: boolean) => void;
  onSetupVault: (passphrase: string, currentPassphrase?: string, rememberInKeyring?: boolean) => Promise<void>;
  onUnlockVault: (passphrase: string, rememberInKeyring?: boolean) => Promise<void>;
  onLockVault: (clearKeyringSlot?: boolean) => Promise<void>;
  migrationSummary?: string;
}

export const VaultControlPanel: React.FC<VaultControlPanelProps> = ({
  vaultStatus,
  busy,
  rememberInKeyring,
  onChangeRememberInKeyring,
  onSetupVault,
  onUnlockVault,
  onLockVault,
  migrationSummary,
}) => {
  const [vaultPassphrase, setVaultPassphrase] = useState("");
  const [vaultCurrentPassphrase, setVaultCurrentPassphrase] = useState("");
  const [showRotateVault, setShowRotateVault] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!vaultPassphrase) return;
    if (vaultStatus.locked) {
      await onUnlockVault(vaultPassphrase, rememberInKeyring);
    } else {
      await onSetupVault(vaultPassphrase, vaultCurrentPassphrase || undefined, rememberInKeyring);
    }
    setVaultPassphrase("");
    setVaultCurrentPassphrase("");
    setShowRotateVault(false);
  };

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-2.5">
      {(!vaultStatus.initialized || vaultStatus.locked || showRotateVault) && (
        <form onSubmit={handleSubmit} className="space-y-2.5">
          <div className="font-semibold text-slate-200 flex flex-wrap items-center gap-1.5">
            {vaultStatus.locked ? (
              <>
                <Unlock className="h-3.5 w-3.5 text-amber-400" />
                Unlock Encrypted Vault (enter Master Passphrase)
              </>
            ) : vaultStatus.initialized ? (
              <>
                <Lock className="h-3.5 w-3.5 text-sky-400" />
                Rotate Master Passphrase
              </>
            ) : (
              <>
                <Lock className="h-3.5 w-3.5 text-emerald-400" />
                Set Master Passphrase &amp; Encrypt Local Secrets
                {migrationSummary && <span className="text-amber-300 font-normal">({migrationSummary})</span>}
              </>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {showRotateVault && vaultStatus.locked && (
              <input
                type="password"
                value={vaultCurrentPassphrase}
                onChange={(e) => setVaultCurrentPassphrase(e.target.value)}
                placeholder="Current passphrase"
                autoComplete="current-password"
                className="flex-1 min-w-[150px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
              />
            )}
            <input
              type="password"
              value={vaultPassphrase}
              onChange={(e) => setVaultPassphrase(e.target.value)}
              placeholder={vaultStatus.locked ? "Enter Master Passphrase" : "New Master Passphrase (min 8 chars)"}
              autoComplete="new-password"
              className="flex-1 min-w-[180px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-white"
            />
            <button
              type="submit"
              disabled={busy || (!vaultStatus.locked && vaultPassphrase.length < 8) || !vaultPassphrase}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {vaultStatus.locked ? "Unlock Vault" : vaultStatus.initialized ? "Update Passphrase" : "Encrypt & Initialize"}
            </button>
            {showRotateVault && (
              <button
                type="button"
                onClick={() => {
                  setShowRotateVault(false);
                  setVaultPassphrase("");
                  setVaultCurrentPassphrase("");
                }}
                className="rounded-lg border border-slate-700 px-2.5 py-1.5 text-slate-300 hover:bg-slate-800"
              >
                Cancel
              </button>
            )}
          </div>
          <label className="flex items-center gap-2 text-[11px] text-slate-400">
            <input
              type="checkbox"
              checked={rememberInKeyring}
              onChange={(e) => onChangeRememberInKeyring(e.target.checked)}
              className="accent-indigo-500"
            />
            Cache wrapped unlock key in OS Keychain ({vaultStatus.keyring_available ? "available" : "unavailable on this OS"})
          </label>
        </form>
      )}

      {vaultStatus.initialized && vaultStatus.unlocked && !showRotateVault && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <span className="text-slate-300">
            OS Keychain slot:{" "}
            <strong>{vaultStatus.keyring_slot_present ? "ACTIVE (zero-prompt unlock)" : "OFF (RAM-only passphrase)"}</strong>
          </span>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => setShowRotateVault(true)}
              className="rounded border border-slate-700 px-2 py-1 text-slate-200 hover:bg-slate-800"
            >
              Change Passphrase
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onLockVault(false)}
              className="rounded border border-amber-700/70 bg-amber-950/50 px-2 py-1 text-amber-200 hover:bg-amber-900/60"
            >
              Lock Session
            </button>
            {vaultStatus.keyring_slot_present && (
              <button
                type="button"
                disabled={busy}
                onClick={() => onLockVault(true)}
                className="rounded border border-rose-700/70 bg-rose-950/50 px-2 py-1 text-rose-200 hover:bg-rose-900/60"
              >
                Clear Keychain Cache
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
