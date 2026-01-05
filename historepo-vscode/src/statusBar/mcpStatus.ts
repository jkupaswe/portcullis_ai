import * as vscode from 'vscode';
import { MCPConnectionStatus } from '../mcp/protocol';

export class MCPStatusBar implements vscode.Disposable {
    private statusBarItem: vscode.StatusBarItem;

    constructor() {
        this.statusBarItem = vscode.window.createStatusBarItem(
            vscode.StatusBarAlignment.Left,
            100
        );
        this.statusBarItem.command = 'portcullis.showOutput';
        this.update('disconnected');
        this.statusBarItem.show();
    }

    update(status: MCPConnectionStatus): void {
        switch (status) {
            case 'connected':
                this.statusBarItem.text = '$(check) Portcullis';
                this.statusBarItem.tooltip = 'Portcullis: Connected and ready';
                this.statusBarItem.backgroundColor = undefined;
                break;
            case 'connecting':
                this.statusBarItem.text = '$(sync~spin) Portcullis';
                this.statusBarItem.tooltip = 'Portcullis: Connecting to MCP server...';
                this.statusBarItem.backgroundColor = undefined;
                break;
            case 'error':
                this.statusBarItem.text = '$(error) Portcullis';
                this.statusBarItem.tooltip = 'Portcullis: Error - Click to see details';
                this.statusBarItem.backgroundColor = new vscode.ThemeColor(
                    'statusBarItem.errorBackground'
                );
                break;
            case 'disconnected':
            default:
                this.statusBarItem.text = '$(circle-slash) Portcullis';
                this.statusBarItem.tooltip = 'Portcullis: Disconnected - Click to initialize';
                this.statusBarItem.backgroundColor = undefined;
                break;
        }
    }

    dispose(): void {
        this.statusBarItem.dispose();
    }
}