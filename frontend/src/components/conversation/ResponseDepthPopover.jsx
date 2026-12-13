import React, { useState, useRef, useEffect } from 'react';

const LEVEL_META = [
  { key: 'low', label: 'Low', color: 'text-sky-300' },
  { key: 'mid', label: 'Mid', color: 'text-indigo-300' },
  { key: 'high', label: 'High', color: 'text-emerald-300' },
];

const ResponseDepthPopover = ({ responseConfig, onUpdateResponseConfig, showToast }) => {
  const [open, setOpen] = useState(false);
  const [customTokens, setCustomTokens] = useState(String(responseConfig?.max_tokens || 3072));
  const [saving, setSaving] = useState(false);
  const rootRef = useRef(null);

  const presets = responseConfig?.presets || { low: 1024, mid: 3072, high: 8192 };
  const limits = responseConfig?.limits || { min: 256, max: 16384 };
  const descriptions = responseConfig?.descriptions || {};
  const activeLevel = responseConfig?.detail_level || 'mid';
  const activeTokens = responseConfig?.max_tokens || presets.mid;

  useEffect(() => {
    setCustomTokens(String(activeTokens));
  }, [activeTokens]);

  useEffect(() => {
    if (!open) return undefined;
    const onOutside = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [open]);

  const applyPreset = async (level) => {
    if (saving) return;
    setSaving(true);
    try {
      const res = await onUpdateResponseConfig?.({ detail_level: level });
      showToast?.('Reply Depth Updated', `${level.toUpperCase()} (${res?.max_tokens || presets[level]} tokens)`);
      setOpen(false);
    } catch (err) {
      showToast?.('Update Failed', err.message);
    } finally {
      setSaving(false);
    }
  };

  const applyCustom = async (e) => {
    e?.preventDefault();
    const num = parseInt(customTokens, 10);
    if (Number.isNaN(num) || num < limits.min || num > limits.max) {
      showToast?.('Invalid Token Limit', `Enter a value between ${limits.min} and ${limits.max}.`);
      return;
    }
    setSaving(true);
    try {
      const res = await onUpdateResponseConfig?.({ detail_level: 'custom', max_tokens: num });
      showToast?.('Token Limit Applied', `${res?.detail_level?.toUpperCase() || 'CUSTOM'} (${res?.max_tokens || num} tokens)`);
      setOpen(false);
    } catch (err) {
      showToast?.('Update Failed', err.message);
    } finally {
      setSaving(false);
    }
  };

  const badgeText = activeLevel === 'custom'
    ? `Custom · ${activeTokens}`
    : `${activeLevel.charAt(0).toUpperCase() + activeLevel.slice(1)} · ${activeTokens}`;

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-lg text-xs border transition ${
          open
            ? 'bg-indigo-600/20 border-indigo-500/50 text-indigo-300'
            : 'bg-slate-900 hover:bg-slate-800 text-slate-300 border-slate-800'
        }`}
        title={`Reply detail level & max tokens (${activeTokens})`}
      >
        <span className="material-symbols-outlined text-[15px] text-emerald-400">subject</span>
        <span className="font-mono whitespace-nowrap">{badgeText}</span>
      </button>

      {open && (
        <div className="absolute right-0 mt-1.5 w-80 bg-slate-900 border border-slate-700/80 rounded-xl shadow-2xl p-3 z-40 space-y-2.5">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Response Length &amp; Depth
            </span>
            <span className="text-[10px] font-mono text-slate-500">
              {limits.min}–{limits.max} tok
            </span>
          </div>

          <div className="space-y-1.5">
            {LEVEL_META.map(({ key, label, color }) => {
              const tok = presets[key];
              const selected = activeLevel === key && activeTokens === tok;
              return (
                <button
                  key={key}
                  type="button"
                  disabled={saving}
                  onClick={() => applyPreset(key)}
                  className={`w-full text-left px-2.5 py-2 rounded-lg border transition flex items-start justify-between gap-2 ${
                    selected
                      ? 'bg-indigo-600/20 border-indigo-500/50 text-slate-100'
                      : 'bg-slate-950/60 hover:bg-slate-800/80 border-slate-800 text-slate-300'
                  }`}
                >
                  <div className="min-w-0">
                    <div className="flex items-center space-x-1.5">
                      <span className={`text-xs font-semibold ${color}`}>{label}</span>
                      {selected && <span className="text-[10px] text-indigo-300 font-mono">Active</span>}
                    </div>
                    <p className="text-[10px] text-slate-400 mt-0.5 leading-snug">
                      {descriptions[key] || ''}
                    </p>
                  </div>
                  <span className="text-[11px] font-mono text-slate-200 bg-slate-800 px-1.5 py-0.5 rounded shrink-0">
                    {tok} tok
                  </span>
                </button>
              );
            })}
          </div>

          <form onSubmit={applyCustom} className="pt-2 border-t border-slate-800 space-y-1.5">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
              Manual Custom Tokens
            </label>
            <div className="flex space-x-1.5">
              <input
                type="number"
                min={limits.min}
                max={limits.max}
                step="128"
                value={customTokens}
                onChange={(e) => setCustomTokens(e.target.value)}
                className="flex-1 bg-slate-950 border border-slate-700 focus:border-indigo-500 rounded-lg px-2.5 py-1.5 text-xs font-mono text-slate-100 focus:outline-none"
                placeholder={`e.g. ${presets.mid}`}
              />
              <button
                type="submit"
                disabled={saving}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium transition disabled:opacity-50"
              >
                Apply
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};

export default ResponseDepthPopover;
