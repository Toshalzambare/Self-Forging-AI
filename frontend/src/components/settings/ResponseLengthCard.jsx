import React, { useState, useEffect } from 'react';

const CARDS = [
  { key: 'low', title: 'Low', subtitle: 'Fast & concise replies', badge: 'Compact' },
  { key: 'mid', title: 'Mid', subtitle: 'Balanced structure & detail', badge: 'Recommended' },
  { key: 'high', title: 'High', subtitle: 'In-depth full breakdown', badge: 'Deep' },
];

export const ResponseLengthCard = ({ responseConfig, onUpdateResponseConfig, showToast }) => {
  const presets = responseConfig?.presets || { low: 1024, mid: 3072, high: 8192 };
  const limits = responseConfig?.limits || { min: 256, max: 16384, forge_floor: 6144 };
  const descriptions = responseConfig?.descriptions || {};
  const activeLevel = responseConfig?.detail_level || 'mid';
  const activeTokens = responseConfig?.max_tokens || presets.mid;

  const [manualValue, setManualValue] = useState(String(activeTokens));
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    setManualValue(String(activeTokens));
  }, [activeTokens]);

  const handlePresetClick = async (key) => {
    setSaving(true);
    try {
      const updated = await onUpdateResponseConfig?.({ detail_level: key });
      showToast?.('Response Depth Updated', `${key.toUpperCase()} active (${updated?.max_tokens || presets[key]} tokens).`);
    } catch (err) {
      showToast?.('Update Failed', err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleManualSave = async (e) => {
    e.preventDefault();
    const parsed = parseInt(manualValue, 10);
    if (Number.isNaN(parsed) || parsed < limits.min || parsed > limits.max) {
      showToast?.('Validation Error', `Token count must be between ${limits.min} and ${limits.max}.`);
      return;
    }
    setSaving(true);
    try {
      const updated = await onUpdateResponseConfig?.({ detail_level: 'custom', max_tokens: parsed });
      showToast?.('Token Limit Saved', `Max reply tokens set to ${updated?.max_tokens || parsed}.`);
    } catch (err) {
      showToast?.('Update Failed', err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h2 className="font-headline-md text-headline-md font-semibold text-on-surface">
          Response Length &amp; Depth Budget
        </h2>
        <p className="font-body-sm text-body-sm text-on-surface-variant mt-0.5">
          Choose Low, Mid, or High detail presets or set an exact manual token limit. Internal tool code generation keeps a safe minimum floor of {limits.forge_floor} tokens.
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {CARDS.map((card) => {
          const tok = presets[card.key];
          const isSelected = activeLevel === card.key && activeTokens === tok;
          return (
            <button
              key={card.key}
              type="button"
              disabled={saving}
              onClick={() => handlePresetClick(card.key)}
              className={`text-left p-5 rounded-2xl border transition shadow-sm ${
                isSelected
                  ? 'bg-surface-container border-primary shadow-md'
                  : 'bg-surface-container-low hover:bg-surface-container border-outline-variant/30'
              }`}
            >
              <div className="flex items-center justify-between">
                <h4 className="font-body-lg text-body-lg font-semibold text-on-surface">{card.title}</h4>
                <span className="px-2 py-0.5 text-[10px] font-mono font-bold rounded-full bg-primary/15 text-primary">
                  {tok} tokens
                </span>
              </div>
              <p className="text-xs font-medium text-on-surface-variant mt-1">{card.subtitle}</p>
              <p className="text-[11px] text-on-surface-variant/80 mt-2 leading-relaxed">
                {descriptions[card.key] || ''}
              </p>
              {isSelected && (
                <div className="mt-3 text-[11px] font-semibold text-primary">Active Preset</div>
              )}
            </button>
          );
        })}
      </div>

      <form onSubmit={handleManualSave} className="bg-surface-container-low rounded-2xl p-6 shadow-sm space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-on-surface">Custom Manual Token Budget</h3>
            <p className="text-xs text-on-surface-variant">
              Preset reference: Low = {presets.low} • Mid = {presets.mid} • High = {presets.high} (Allowed: {limits.min} – {limits.max})
            </p>
          </div>
          <span className="text-xs font-mono px-2.5 py-1 rounded-lg bg-surface-container text-primary">
            Current: {activeLevel.toUpperCase()} ({activeTokens} tok)
          </span>
        </div>

        <div className="flex flex-col sm:flex-row gap-3">
          <input
            type="number"
            min={limits.min}
            max={limits.max}
            step="128"
            value={manualValue}
            onChange={(e) => setManualValue(e.target.value)}
            className="flex-1 px-4 py-2.5 rounded-xl bg-surface-container text-on-surface font-mono text-sm focus:outline-none focus:ring-1 focus:ring-primary"
            required
          />
          <button
            type="submit"
            disabled={saving}
            className="px-5 py-2.5 rounded-xl bg-primary text-on-primary text-xs font-semibold hover:bg-primary-container transition disabled:opacity-50"
          >
            {saving ? 'Applying...' : 'Apply Custom Token Limit'}
          </button>
        </div>
      </form>
    </div>
  );
};
