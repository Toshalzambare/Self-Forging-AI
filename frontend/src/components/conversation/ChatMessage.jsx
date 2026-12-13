import React, { useState } from 'react';
import AttachmentBadge from './AttachmentBadge.jsx';
import GeneratedFileCard from './GeneratedFileCard.jsx';
import ThinkingBlock from './ThinkingBlock.jsx';
import CitationModal from './CitationModal.jsx';
import { renderContentWithCitations } from './citationParser.jsx';

const ChatMessage = ({ message, onRetry, attachments = [], conversationId, isHighlighted = false }) => {
  const [copied, setCopied] = useState(false);
  const [selectedCitation, setSelectedCitation] = useState(null);
  const isUser = message.role === 'user';
  const isLoading = message.isLoading;

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content || message.text || '');
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const formattedTime = message.created_at
    ? new Date(message.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    : message.time || '';

  const forgeData = message.forge_data || {};
  const thinkingText = message.thinking || forgeData.thinking_log || '';
  const thinkingDurationMs = message.thinkingDurationMs || forgeData.thinking_duration_ms || 0;
  const forgedTool =
    forgeData.forged_tool ||
    message.forgedTool ||
    (forgeData.code || forgeData.tests || forgeData.tool_name
      ? {
          name: forgeData.tool_name || forgeData.tool_id || 'Synthesized Tool',
          code: forgeData.code || '',
          schema: forgeData.schema || null,
          tests: forgeData.tests || '',
        }
      : null);
  const generatedFiles = forgeData.generated_files || message.generated_files || [];
  const promptAttachments = isUser
    ? (message.attachments?.length > 0 ? message.attachments : forgeData.attachments || [])
    : [];
  const mergedAttachments =
    attachments?.length > 0
      ? attachments
      : forgeData.attachments?.length > 0
      ? forgeData.attachments
      : message.attachments || [];

  return (
    <div
      id={message.id ? `msg-${message.id}` : undefined}
      className={`flex w-full ${isUser ? 'justify-end' : 'justify-start'} animate-fadeIn mb-5 transition-all duration-300 ${
        isHighlighted ? 'ring-2 ring-indigo-400/90 bg-indigo-500/5 rounded-2xl p-1.5 -m-1.5 shadow-lg shadow-indigo-500/20' : ''
      }`}
    >
      <div className={`flex max-w-[92%] sm:max-w-[85%] md:max-w-[80%] space-x-3 ${isUser ? 'flex-row-reverse space-x-reverse' : 'flex-row'}`}>
        {/* Avatar */}
        <div
          className={`w-8 h-8 rounded-xl flex-shrink-0 flex items-center justify-center shadow-md ${
            isUser
              ? 'bg-gradient-to-tr from-indigo-600 to-indigo-500 text-white'
              : 'bg-gradient-to-tr from-purple-600 to-indigo-600 text-white border border-purple-400/20'
          }`}
        >
          <span className="material-symbols-outlined text-[18px]">
            {isUser ? 'person' : 'auto_awesome'}
          </span>
        </div>

        {/* Message Content Container */}
        <div className="flex-1 min-w-0">
          {/* Header (Role & Time) */}
          <div className={`flex items-center space-x-2 mb-1 text-[11px] text-slate-500 ${isUser ? 'justify-end' : 'justify-start'}`}>
            <span className="font-semibold text-slate-400">{isUser ? 'You' : 'Self-Forging Agent'}</span>
            {formattedTime && <span>• {formattedTime}</span>}
          </div>

          {/* Bubble Body */}
          <div
            className={`p-4 rounded-2xl text-xs sm:text-sm leading-relaxed ${
              isUser
                ? 'bg-indigo-600 text-white rounded-tr-sm shadow-lg shadow-indigo-600/10'
                : 'bg-slate-900/90 text-slate-200 border border-slate-800 rounded-tl-sm shadow-xl backdrop-blur-md'
            }`}
          >
            {/* Collapsible Agent Thinking Process */}
            {!isUser && (thinkingText || message.isThinking) && (
              <ThinkingBlock
                thinking={thinkingText}
                isThinking={message.isThinking}
                durationMs={thinkingDurationMs}
              />
            )}

            {/* Sent Attachments displayed cleanly with the User Prompt (like GPT/Claude/Gemini) */}
            {isUser && promptAttachments.length > 0 && (
              <div className="flex flex-wrap gap-2 mb-2.5 pb-2 border-b border-indigo-400/30">
                {promptAttachments.map((att, i) => (
                  <button
                    key={att.id || i}
                    type="button"
                    onClick={() => setSelectedCitation({ type: 'doc', target: att.filename })}
                    className="text-left hover:opacity-90 transition"
                    title={`Inspect ${att.filename}`}
                  >
                    <AttachmentBadge attachment={att} />
                  </button>
                ))}
              </div>
            )}

            {isLoading && !message.content ? (
              <div className="flex items-center space-x-2 text-slate-400 py-1">
                <span className="material-symbols-outlined text-[18px] animate-spin text-indigo-400">
                  sync
                </span>
                <span className="text-xs">Reasoning and analyzing capabilities...</span>
              </div>
            ) : (
              <div className="break-words text-xs sm:text-sm leading-relaxed">
                {renderContentWithCitations(message.content || message.text, setSelectedCitation)}
                {message.isStreaming && (
                  <span
                    className="inline-block w-1.5 h-4 ml-1 align-middle bg-indigo-400 animate-pulse rounded-sm"
                    aria-label="streaming cursor"
                  />
                )}
              </div>
            )}

            {/* Error Message & Retry */}
            {message.isError && (
              <div className="mt-3 flex items-center space-x-2 text-rose-300 text-xs">
                <span className="material-symbols-outlined text-[16px]">error</span>
                <span>Generation interrupted.</span>
                {onRetry && (
                  <button
                    type="button"
                    onClick={onRetry}
                    className="ml-2 underline hover:text-white"
                  >
                    Retry
                  </button>
                )}
              </div>
            )}

            {/* Downloadable Files Generated by Tool */}
            {!isUser && generatedFiles.length > 0 && (
              <div className="space-y-2 mt-2">
                {generatedFiles.map((file, i) => (
                  <GeneratedFileCard
                    key={file.id || `${file.filename}-${i}`}
                    file={file}
                    conversationId={conversationId}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Footer Actions */}
          {!isLoading && !message.isError && (
            <div className={`flex items-center space-x-2 mt-1.5 ${isUser ? 'justify-end' : 'justify-start'}`}>
              <button
                type="button"
                onClick={handleCopy}
                className="text-[11px] text-slate-500 hover:text-slate-300 flex items-center space-x-1 transition px-1 py-0.5 rounded"
                title="Copy message"
              >
                <span className="material-symbols-outlined text-[13px]">
                  {copied ? 'check' : 'content_copy'}
                </span>
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Interactive Citation Inspector Modal */}
      <CitationModal
        isOpen={Boolean(selectedCitation)}
        citation={selectedCitation}
        toolData={forgedTool || forgeData}
        attachments={mergedAttachments}
        conversationId={conversationId}
        onClose={() => setSelectedCitation(null)}
      />
    </div>
  );
};

export default React.memo(ChatMessage, (prevProps, nextProps) => {
  return (
    prevProps.message.id === nextProps.message.id &&
    prevProps.message.content === nextProps.message.content &&
    prevProps.message.text === nextProps.message.text &&
    prevProps.message.isStreaming === nextProps.message.isStreaming &&
    prevProps.message.isThinking === nextProps.message.isThinking &&
    prevProps.message.thinking === nextProps.message.thinking &&
    prevProps.message.isLoading === nextProps.message.isLoading &&
    prevProps.message.isError === nextProps.message.isError &&
    prevProps.message.forge_data === nextProps.message.forge_data &&
    prevProps.message.attachments === nextProps.message.attachments &&
    prevProps.isHighlighted === nextProps.isHighlighted &&
    prevProps.attachments === nextProps.attachments &&
    prevProps.conversationId === nextProps.conversationId &&
    prevProps.onRetry === nextProps.onRetry
  );
});
