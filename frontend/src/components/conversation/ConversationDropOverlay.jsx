import React from 'react';

const ConversationDropOverlay = ({ visible }) => {
  if (!visible) return null;

  return (
    <div className="absolute inset-0 z-40 bg-slate-950/80 backdrop-blur-md flex items-center justify-center p-6 pointer-events-none animate-fadeIn">
      <div className="max-w-md w-full rounded-2xl border-2 border-dashed border-indigo-400/70 bg-indigo-950/30 p-8 text-center shadow-2xl space-y-3">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-indigo-500/20 border border-indigo-400/30 text-indigo-300 flex items-center justify-center">
          <span className="material-symbols-outlined text-[32px]">upload_file</span>
        </div>
        <h3 className="text-base font-semibold text-white">Drop files anywhere to attach</h3>
        <p className="text-xs text-slate-300 leading-relaxed">
          Release to upload and parse any document, spreadsheet (Excel/CSV), presentation (PPT/PPTX), Word, PDF, JSON, or code file.
        </p>
      </div>
    </div>
  );
};

export default ConversationDropOverlay;
