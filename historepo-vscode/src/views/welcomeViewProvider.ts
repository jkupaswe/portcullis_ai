/**
 * Welcome view provider for initial onboarding.
 * 
 * Displayed when the extension is first installed or when
 * no analysis has been run. Guides users through setup.
 */
import * as vscode from 'vscode';

/**
 * Webview provider for the welcome view.
 * 
 * Note: For V1, we use the built-in viewsWelcome contribution
 * in package.json instead of a custom webview. This class is
 * provided for future enhancement with richer welcome content.
 */
export class WelcomeViewProvider implements vscode.WebviewViewProvider {
    public static readonly viewType = 'historepo.welcome';

    constructor(private readonly _extensionUri: vscode.Uri) {}

    resolveWebviewView(
        webviewView: vscode.WebviewView,
        _context: vscode.WebviewViewResolveContext,
        _token: vscode.CancellationToken
    ): void {
        webviewView.webview.options = {
            enableScripts: true,
            localResourceRoots: [this._extensionUri],
        };

        webviewView.webview.html = this._getHtmlContent(webviewView.webview);

        // Handle messages from the webview
        webviewView.webview.onDidReceiveMessage((message) => {
            switch (message.command) {
                case 'startAnalysis':
                    vscode.commands.executeCommand('historepo.startAnalysis');
                    break;
                case 'openDocs':
                    vscode.env.openExternal(vscode.Uri.parse('https://github.com/historepo/historepo-ai'));
                    break;
            }
        });
    }

    private _getHtmlContent(webview: vscode.Webview): string {
        return `<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Welcome to Historepo</title>
    <style>
        body {
            font-family: var(--vscode-font-family);
            color: var(--vscode-foreground);
            padding: 20px;
            line-height: 1.6;
        }
        h1 {
            font-size: 1.4em;
            margin-bottom: 16px;
            color: var(--vscode-textLink-foreground);
        }
        p {
            margin-bottom: 12px;
        }
        .feature-list {
            margin: 16px 0;
            padding-left: 20px;
        }
        .feature-list li {
            margin-bottom: 8px;
        }
        .cta-button {
            background: var(--vscode-button-background);
            color: var(--vscode-button-foreground);
            border: none;
            padding: 8px 16px;
            cursor: pointer;
            border-radius: 2px;
            font-size: 14px;
            margin-right: 8px;
            margin-top: 16px;
        }
        .cta-button:hover {
            background: var(--vscode-button-hoverBackground);
        }
        .secondary-button {
            background: var(--vscode-button-secondaryBackground);
            color: var(--vscode-button-secondaryForeground);
        }
        .secondary-button:hover {
            background: var(--vscode-button-secondaryHoverBackground);
        }
    </style>
</head>
<body>
    <h1>🕰️ Historepo - Temporal Code Intelligence</h1>
    
    <p>Understand your code's history before making changes.</p>
    
    <ul class="feature-list">
        <li><strong>Safety Checks:</strong> Assess risk before modifying code</li>
        <li><strong>Symbol History:</strong> See how code evolved over time</li>
        <li><strong>Breaking Changes:</strong> Detect potentially breaking modifications</li>
        <li><strong>Chesterton's Fence:</strong> Understand why code exists</li>
    </ul>
    
    <p>Get started by running an analysis on your repository:</p>
    
    <button class="cta-button" onclick="startAnalysis()">
        ▶️ Start Analysis
    </button>
    <button class="cta-button secondary-button" onclick="openDocs()">
        📖 Learn More
    </button>

    <script>
        const vscode = acquireVsCodeApi();
        
        function startAnalysis() {
            vscode.postMessage({ command: 'startAnalysis' });
        }
        
        function openDocs() {
            vscode.postMessage({ command: 'openDocs' });
        }
    </script>
</body>
</html>`;
    }
}