import React, { useState, useEffect, useMemo } from 'react';
import { apiFetch } from '../config.js';
import ModelListRow from './ModelListRow.jsx';

const ModelModal = ({
  isOpen,
  onClose,
  selectedModel,
  onSelectModel,
  availableModels = [],
  modelsEndpoint = '',
  modelsMode = 'gateway',
  modelsLoading = false,
  modelsError = null,
  onRefreshModels,
}) => {
  const [modelInput, setModelInput] = useState(selectedModel || '');
  const [searchQuery, setSearchQuery] = useState('');
  const [showUnavailable, setShowUnavailable] = useState(false);
  const [testing, setTesting] = useState(false);
  const [probeResult, setProbeResult] = useState(null);

  const readyCount = useMemo(() => availableModels.filter((m) => m.is_available).length, [availableModels]);

  useEffect(() => {
    if (isOpen) {
      setModelInput(selectedModel || '');
      setSearchQuery('');
      setProbeResult(null);
      if (availableModels.length === 0 && !modelsLoading) {
        onRefreshModels?.();
      }
    }
  }, [isOpen, selectedModel]);

  const filteredModels = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return availableModels.filter((m) => {
      if (!showUnavailable && readyCount > 0 && !m.is_available) return false;
      if (!q) return true;
      return m.id.toLowerCase().includes(q) || (m.owned_by || '').toLowerCase().includes(q);
    });
  }, [availableModels, searchQuery, showUnavailable, readyCount]);

  if (!isOpen) return null;

  const handleTestModel = async () => {
    const target = modelInput.trim();
    if (!target || testing) return;
    setTesting(true);
    setProbeResult(null);
    try {
      const res = await apiFetch('/api/settings/models/test', {
        method: 'POST',
        body: JSON.stringify({ model: target }),
      });
      setProbeResult(res);
    } catch (err) {
      setProbeResult({ ok: false, message: err.message || 'Test failed' });
    } finally {
      setTesting(false);
    }
  };

  const handleApply = () => {
    const finalModel = modelInput.trim();
    if (!finalModel) return;
    onSelectModel(finalModel);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm flex items-center justify-center p-4" onClick={onClose}>
      <div
        className="bg-surface-container-low border border-outline-variant/40 rounded-2xl w-full max-w-xl p-6 shadow-2xl space-y-4 animate-in fade-in duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-outline-variant/20 pb-3">
          <div className="flex items-center space-x-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-primary-container/20 border border-primary/30 flex items-center justify-center text-primary shrink-0">
              <span className="material-symbols-outlined text-[18px]">neurology</span>
            </div>
            <div className="min-w-0">
              <div className="flex items-center space-x-2">
                <h3 className="font-headline-sm text-headline-sm font-semibold text-on-surface">Connected Models</h3>
                {modelsMode === 'ollama' && (
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-semibold">
                    Local Ollama
                  </span>
                )}
              </div>
              <p className="text-[11px] font-mono text-on-surface-variant truncate">
                {modelsEndpoint || 'Configured LLM Gateway'}
              </p>
            </div>
          </div>
          <div className="flex items-center space-x-1">
            <button
              type="button"
              onClick={onRefreshModels}
              disabled={modelsLoading}
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors disabled:opacity-50"
              title="Refresh & re-verify live models"
            >
              <span className={`material-symbols-outlined text-[18px] ${modelsLoading ? 'animate-spin' : ''}`}>refresh</span>
            </button>
            <button
              type="button"
              className="p-1.5 rounded-lg text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors"
              onClick={onClose}
            >
              <span className="material-symbols-outlined text-[20px]">close</span>
            </button>
          </div>
        </div>

        {/* Selected Model Input + Test */}
        <div className="space-y-1.5">
          <label className="text-xs font-semibold uppercase tracking-wider text-on-surface-variant flex items-center justify-between">
            <span>Locked Model ID</span>
            <span className="text-[11px] text-primary font-mono truncate max-w-[240px]">
              {modelInput || 'none selected'}
            </span>
          </label>
          <div className="flex space-x-2">
            <input
              type="text"
              value={modelInput}
              onChange={(e) => {
                setModelInput(e.target.value);
                setProbeResult(null);
              }}
              onKeyDown={(e) => e.key === 'Enter' && handleApply()}
              placeholder="Pick a connected model below or type exact model ID..."
              className="flex-1 bg-surface-container-lowest border border-outline-variant/50 focus:border-primary rounded-xl px-3.5 py-2 text-sm font-mono text-on-surface placeholder:text-on-surface-variant/40 focus:outline-none focus:ring-1 focus:ring-primary/40 transition-colors"
            />
            <button
              type="button"
              onClick={handleTestModel}
              disabled={!modelInput.trim() || testing}
              className="px-3 py-2 rounded-xl bg-surface-container hover:bg-surface-container-high border border-outline-variant/40 text-xs font-medium text-on-surface transition disabled:opacity-50"
            >
              {testing ? 'Testing...' : 'Test'}
            </button>
          </div>
          {probeResult && (
            <div className={`text-[11px] font-mono px-2.5 py-1.5 rounded-lg border ${probeResult.ok ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300' : 'bg-rose-500/10 border-rose-500/30 text-rose-300'}`}>
              {probeResult.ok ? '✓ Ready: model responded HTTP 200' : `✗ ${probeResult.message}`}
            </div>
          )}
        </div>

        {/* Search & Filter */}
        <div className="flex flex-col sm:flex-row sm:items-center gap-2">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={`Search ${readyCount > 0 && !showUnavailable ? readyCount : availableModels.length} models...`}
            className="flex-1 bg-surface-container-lowest border border-outline-variant/40 focus:border-primary rounded-xl px-3 py-1.5 text-xs text-on-surface placeholder:text-on-surface-variant/50 focus:outline-none"
          />
          {readyCount > 0 && availableModels.length > readyCount && (
            <button
              type="button"
              onClick={() => setShowUnavailable((v) => !v)}
              className={`px-3 py-1.5 rounded-xl text-[11px] font-medium border transition ${
                showUnavailable
                  ? 'bg-amber-500/15 border-amber-500/40 text-amber-300'
                  : 'bg-surface-container border-outline-variant/30 text-on-surface-variant hover:text-on-surface'
              }`}
            >
              {showUnavailable ? `Ready Only (${readyCount})` : `Show All (${availableModels.length})`}
            </button>
          )}
        </div>

        {modelsError && (
          <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {modelsError}
          </div>
        )}

        {/* Live Models List */}
        <div className="max-h-60 overflow-y-auto space-y-1.5 pr-1 custom-scrollbar">
          {modelsLoading && availableModels.length === 0 ? (
            <div className="py-10 text-center text-xs text-on-surface-variant">
              Verifying connected providers and fetching models...
            </div>
          ) : filteredModels.length === 0 ? (
            <div className="py-10 text-center text-xs text-on-surface-variant">
              No matching models found. Try clicking Show All or Refresh.
            </div>
          ) : (
            filteredModels.map((m) => (
              <ModelListRow
                key={m.id}
                model={m}
                isSelected={modelInput.trim() === m.id}
                onSelect={(id) => {
                  setModelInput(id);
                  setProbeResult(null);
                }}
              />
            ))
          )}
        </div>

        {/* Footer */}
        <div className="flex flex-col sm:flex-row justify-end pt-3 gap-2 sm:space-x-2 border-t border-outline-variant/20">
          <button
            type="button"
            className="px-4 py-2 rounded-xl text-sm text-on-surface-variant hover:text-on-surface hover:bg-surface-container transition-colors order-2 sm:order-1"
            onClick={onClose}
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={!modelInput.trim()}
            className="px-5 py-2 rounded-xl bg-primary text-on-primary font-medium text-sm hover:bg-primary-container transition-all order-1 sm:order-2 shadow-sm disabled:opacity-50"
            onClick={handleApply}
          >
            Lock &amp; Apply Model
          </button>
        </div>
      </div>
    </div>
  );
};

export default ModelModal;
