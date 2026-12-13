import React from 'react';

const formatCtx = (len) => {
  if (!len || Number.isNaN(Number(len))) return null;
  const n = Number(len);
  if (n >= 1000000) return `${(n / 1000000).toFixed(n % 1000000 === 0 ? 0 : 1)}M ctx`;
  if (n >= 1000) return `${Math.round(n / 1000)}K ctx`;
  return `${n} ctx`;
};

const ModelListRow = ({ model, isSelected, onSelect }) => {
  const ctx = formatCtx(model.context_length);

  return (
    <div
      onClick={() => onSelect(model.id)}
      title={model.status_reason || model.owned_by}
      className={`flex items-center p-2.5 rounded-xl cursor-pointer border transition-all ${
        isSelected
          ? 'bg-surface-container border-primary/70 shadow-sm'
          : 'bg-surface-container-lowest/60 border-outline-variant/30 hover:border-outline-variant/60 hover:bg-surface-container/50'
      }`}
    >
      <div
        className={`w-3.5 h-3.5 rounded-full border mr-3 flex items-center justify-center shrink-0 ${
          isSelected ? 'border-primary bg-primary' : 'border-outline-variant'
        }`}
      >
        {isSelected && <div className="w-1.5 h-1.5 rounded-full bg-on-primary" />}
      </div>
      <div className="flex-1 min-w-0 flex items-center justify-between gap-2">
        <code className="text-xs font-semibold text-on-surface font-mono truncate">{model.id}</code>
        <div className="flex items-center space-x-1 shrink-0">
          {ctx && (
            <span className="text-[10px] px-1.5 py-0.5 rounded bg-surface-container-high text-on-surface-variant font-mono">
              {ctx}
            </span>
          )}
          <span
            className={`text-[10px] px-1.5 py-0.5 rounded-full border font-medium ${
              model.is_combo
                ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
                : model.is_available
                ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                : 'bg-slate-800 text-slate-400 border-slate-700'
            }`}
          >
            {model.is_combo ? 'Combo' : model.owned_by}
          </span>
        </div>
      </div>
    </div>
  );
};

export default ModelListRow;
