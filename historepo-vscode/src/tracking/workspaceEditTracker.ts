/**
 * Workspace Edit Tracker
 *
 * Monitors document changes and workspace edits to detect when
 * GitHub Copilot applies edits to the workspace.
 *
 * Uses heuristics to identify likely Copilot edits:
 * - Large multi-line insertions (typical of code generation)
 * - Edits shortly after chat participant usage
 * - Code block patterns (function definitions, class bodies)
 * - Rapid multi-file edits (workspace refactoring)
 */

import * as vscode from 'vscode';
import * as path from 'path';
import { telemetry } from '../telemetry';

// Thresholds for detecting Copilot-like edits
const COPILOT_EDIT_THRESHOLDS = {
    // Minimum characters for "large insertion" (likely generated code)
    LARGE_INSERTION_CHARS: 50,
    // Minimum lines for multi-line insertion
    MULTI_LINE_MIN: 3,
    // Time window (ms) after chat interaction to consider edits as Copilot-related
    CHAT_CORRELATION_WINDOW_MS: 30000, // 30 seconds
    // Minimum chars to track (ignore tiny edits like single chars)
    MIN_CHARS_TO_TRACK: 10,
    // Debounce time for rapid edits (ms)
    DEBOUNCE_MS: 500,
};

interface EditEvent {
    timestamp: number;
    document: vscode.TextDocument;
    changes: readonly vscode.TextDocumentContentChangeEvent[];
}

export class WorkspaceEditTracker implements vscode.Disposable {
    private disposables: vscode.Disposable[] = [];
    private lastChatInteractionTime: number = 0;
    private pendingEditEvents: EditEvent[] = [];
    private debounceTimer: NodeJS.Timeout | null = null;
    private enabled: boolean = true;

    constructor() {
        this.setupListeners();
    }

    /**
     * Set up VS Code event listeners for tracking edits.
     */
    private setupListeners(): void {
        // Track document changes (all text edits)
        this.disposables.push(
            vscode.workspace.onDidChangeTextDocument(this.handleDocumentChange.bind(this))
        );

        // Track file creations
        this.disposables.push(
            vscode.workspace.onDidCreateFiles(this.handleFilesCreated.bind(this))
        );

        // Track when text editor selection changes (can indicate accepting completions)
        this.disposables.push(
            vscode.window.onDidChangeTextEditorSelection(this.handleSelectionChange.bind(this))
        );
    }

    /**
     * Record that a chat interaction occurred.
     * Call this when user submits to Copilot chat.
     */
    public recordChatInteraction(): void {
        this.lastChatInteractionTime = Date.now();
        telemetry.copilotInteraction('chat_submitted');
    }

    /**
     * Handle document change events.
     */
    private handleDocumentChange(event: vscode.TextDocumentChangeEvent): void {
        if (!this.enabled) return;

        // Ignore non-file documents (output panels, etc.)
        if (event.document.uri.scheme !== 'file') return;

        // Ignore empty changes
        if (event.contentChanges.length === 0) return;

        // Queue the edit event for debounced processing
        this.pendingEditEvents.push({
            timestamp: Date.now(),
            document: event.document,
            changes: event.contentChanges
        });

        // Debounce processing to batch rapid edits
        if (this.debounceTimer) {
            clearTimeout(this.debounceTimer);
        }
        this.debounceTimer = setTimeout(() => {
            this.processEditEvents();
        }, COPILOT_EDIT_THRESHOLDS.DEBOUNCE_MS);
    }

    /**
     * Process queued edit events.
     */
    private processEditEvents(): void {
        if (this.pendingEditEvents.length === 0) return;

        // Group events by document
        const eventsByDoc = new Map<string, EditEvent[]>();
        for (const event of this.pendingEditEvents) {
            const key = event.document.uri.toString();
            if (!eventsByDoc.has(key)) {
                eventsByDoc.set(key, []);
            }
            eventsByDoc.get(key)!.push(event);
        }

        // Process each document's changes
        for (const [, events] of eventsByDoc) {
            this.analyzeDocumentEdits(events);
        }

        // Clear pending events
        this.pendingEditEvents = [];
    }

    /**
     * Analyze edits to a single document.
     */
    private analyzeDocumentEdits(events: EditEvent[]): void {
        if (events.length === 0) return;

        const document = events[0].document;
        const allChanges = events.flatMap(e => [...e.changes]);

        // Calculate metrics
        let totalCharsAdded = 0;
        let totalCharsRemoved = 0;
        let totalLinesChanged = 0;

        for (const change of allChanges) {
            totalCharsAdded += change.text.length;
            totalCharsRemoved += change.rangeLength;
            totalLinesChanged += (change.text.match(/\n/g) || []).length + 1;
        }

        // Skip tiny edits (typing single characters, etc.)
        if (totalCharsAdded < COPILOT_EDIT_THRESHOLDS.MIN_CHARS_TO_TRACK &&
            totalCharsRemoved < COPILOT_EDIT_THRESHOLDS.MIN_CHARS_TO_TRACK) {
            return;
        }

        const isLargeInsertion = totalCharsAdded >= COPILOT_EDIT_THRESHOLDS.LARGE_INSERTION_CHARS;
        const isMultiLineChange = totalLinesChanged >= COPILOT_EDIT_THRESHOLDS.MULTI_LINE_MIN;
        const timeSinceChat = Date.now() - this.lastChatInteractionTime;
        const isNearChat = timeSinceChat < COPILOT_EDIT_THRESHOLDS.CHAT_CORRELATION_WINDOW_MS;

        // Determine if this is likely a Copilot edit
        const likelyCopilotEdit = this.assessCopilotLikelihood(
            allChanges,
            isLargeInsertion,
            isMultiLineChange,
            isNearChat
        );

        // Track the document change
        telemetry.documentChanged({
            languageId: document.languageId,
            changeCount: allChanges.length,
            totalLinesChanged,
            totalCharsAdded,
            totalCharsRemoved,
            isLargeInsertion,
            isMultiLineChange,
            timeSinceLastChatMs: this.lastChatInteractionTime > 0 ? timeSinceChat : undefined,
            likelyCopilotEdit
        });

        // If likely Copilot edit, fire additional event with details
        if (likelyCopilotEdit) {
            const triggers = this.identifyTriggers(allChanges, isLargeInsertion, isMultiLineChange, isNearChat);
            const editType = this.classifyEditType(allChanges, isNearChat);
            const confidence = this.calculateConfidence(triggers);

            telemetry.copilotEditDetected({
                editType,
                languageId: document.languageId,
                linesInserted: totalLinesChanged,
                charsInserted: totalCharsAdded,
                confidence,
                triggers
            });
        }
    }

    /**
     * Assess whether an edit is likely from Copilot.
     */
    private assessCopilotLikelihood(
        changes: readonly vscode.TextDocumentContentChangeEvent[],
        isLargeInsertion: boolean,
        isMultiLineChange: boolean,
        isNearChat: boolean
    ): boolean {
        // Strong indicator: Large multi-line insertion near chat interaction
        if (isLargeInsertion && isMultiLineChange && isNearChat) {
            return true;
        }

        // Check for code patterns typical of Copilot
        for (const change of changes) {
            const text = change.text;

            // Function/method definition pattern
            if (/^(async\s+)?(function|def|const|let|var|public|private|protected)\s+\w+/.test(text.trim())) {
                if (isMultiLineChange) return true;
            }

            // Class definition pattern
            if (/^(export\s+)?(class|interface|type|struct|enum)\s+\w+/.test(text.trim())) {
                return true;
            }

            // Import statement block
            if (/^import\s+/.test(text.trim()) && isMultiLineChange) {
                return true;
            }

            // JSDoc/docstring pattern followed by code
            if (/^\/\*\*|^"""|^'''/.test(text.trim()) && text.length > 100) {
                return true;
            }
        }

        // Moderate indicator: Large insertion without chat (could be inline completion)
        if (isLargeInsertion && isMultiLineChange) {
            return true;
        }

        return false;
    }

    /**
     * Identify what triggered the Copilot edit detection.
     */
    private identifyTriggers(
        changes: readonly vscode.TextDocumentContentChangeEvent[],
        isLargeInsertion: boolean,
        isMultiLineChange: boolean,
        isNearChat: boolean
    ): string[] {
        const triggers: string[] = [];

        if (isLargeInsertion) triggers.push('large_insertion');
        if (isMultiLineChange) triggers.push('multi_line');
        if (isNearChat) triggers.push('near_chat');

        for (const change of changes) {
            const text = change.text.trim();
            if (/^(async\s+)?(function|def|const|let|var)\s+\w+/.test(text)) {
                triggers.push('function_pattern');
            }
            if (/^(export\s+)?(class|interface|type)\s+\w+/.test(text)) {
                triggers.push('class_pattern');
            }
            if (/^import\s+/.test(text)) {
                triggers.push('import_pattern');
            }
            if (/^\/\*\*|^"""|^'''/.test(text)) {
                triggers.push('docstring_pattern');
            }
        }

        return [...new Set(triggers)]; // Remove duplicates
    }

    /**
     * Classify the type of Copilot edit.
     */
    private classifyEditType(
        changes: readonly vscode.TextDocumentContentChangeEvent[],
        isNearChat: boolean
    ): 'inline_completion' | 'chat_edit' | 'code_action' | 'unknown' {
        if (isNearChat) {
            return 'chat_edit';
        }

        // Check if it looks like an inline completion (cursor at end of insertion)
        for (const change of changes) {
            // Inline completions typically insert at cursor with no deletion
            if (change.rangeLength === 0 && change.text.length > 0) {
                return 'inline_completion';
            }
        }

        // Multiple separate edits might be a code action (refactoring)
        if (changes.length > 2) {
            return 'code_action';
        }

        return 'unknown';
    }

    /**
     * Calculate confidence level based on triggers.
     */
    private calculateConfidence(triggers: string[]): 'high' | 'medium' | 'low' {
        const highConfidenceTriggers = ['near_chat', 'class_pattern', 'docstring_pattern'];
        const mediumConfidenceTriggers = ['function_pattern', 'multi_line', 'large_insertion'];

        const highCount = triggers.filter(t => highConfidenceTriggers.includes(t)).length;
        const mediumCount = triggers.filter(t => mediumConfidenceTriggers.includes(t)).length;

        if (highCount >= 2 || (highCount >= 1 && mediumCount >= 2)) {
            return 'high';
        }
        if (highCount >= 1 || mediumCount >= 2) {
            return 'medium';
        }
        return 'low';
    }

    /**
     * Handle file creation events.
     */
    private handleFilesCreated(event: vscode.FileCreateEvent): void {
        if (!this.enabled) return;

        for (const file of event.files) {
            const filePath = file.fsPath;
            const extension = path.extname(filePath);
            const inAgentsDir = filePath.includes('.github/agents') || filePath.includes('.github\\agents');

            telemetry.fileCreated({
                languageId: this.getLanguageIdFromExtension(extension),
                inAgentsDir,
                fileExtension: extension || 'none'
            });
        }
    }

    /**
     * Handle selection changes (can help detect accepting completions).
     */
    private handleSelectionChange(event: vscode.TextEditorSelectionChangeEvent): void {
        // Track when selection jumps (might indicate accepting a completion)
        // This is a weaker signal, so we don't fire telemetry directly
        // but could be used for correlation in the future
    }

    /**
     * Get language ID from file extension.
     */
    private getLanguageIdFromExtension(extension: string): string | undefined {
        const extensionMap: Record<string, string> = {
            '.ts': 'typescript',
            '.tsx': 'typescriptreact',
            '.js': 'javascript',
            '.jsx': 'javascriptreact',
            '.py': 'python',
            '.java': 'java',
            '.go': 'go',
            '.rs': 'rust',
            '.cpp': 'cpp',
            '.c': 'c',
            '.cs': 'csharp',
            '.rb': 'ruby',
            '.php': 'php',
            '.md': 'markdown',
            '.json': 'json',
            '.yaml': 'yaml',
            '.yml': 'yaml',
        };
        return extensionMap[extension.toLowerCase()];
    }

    /**
     * Enable or disable tracking.
     */
    public setEnabled(enabled: boolean): void {
        this.enabled = enabled;
    }

    /**
     * Dispose of all listeners.
     */
    public dispose(): void {
        if (this.debounceTimer) {
            clearTimeout(this.debounceTimer);
        }
        for (const disposable of this.disposables) {
            disposable.dispose();
        }
        this.disposables = [];
    }
}
