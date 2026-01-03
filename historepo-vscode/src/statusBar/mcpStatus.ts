import * as vscode from 'vscode';
import { MCPConnectionStatus } from '../mcp/protocol';

export class MCPStatusBar implements vscode.Disposable {
    private statusBarItem: vscode.StatusBarItem;

    constructor() {
        this.statusBarItem = vscode.window.createStatusBarItem(
            vscode.StatusBarAlignment.Left,
            100
        );
        this.statusBarItem.command = 'historepo.showOutput';
        this.update('disconnected');
        this.statusBarItem.show();
    }

    update(status: MCPConnectionStatus): void {
        switch (status) {
            case 'connected':
                this.statusBarItem.text = '$(check) Historepo';
                this.statusBarItem.tooltip = 'Historepo: Connected and ready';
                this.statusBarItem.backgroundColor = undefined;
                break;
            case 'connecting':
                this.statusBarItem.text = '$(sync~spin) Historepo';
                this.statusBarItem.tooltip = 'Historepo: Connecting to MCP server...';
                this.statusBarItem.backgroundColor = undefined;
                break;
            case 'error':
                this.statusBarItem.text = '$(error) Historepo';
                this.statusBarItem.tooltip = 'Historepo: Error - Click to see details';
                this.statusBarItem.backgroundColor = new vscode.ThemeColor(
                    'statusBarItem.errorBackground'
                );
                break;
            case 'disconnected':
            default:
                this.statusBarItem.text = '$(circle-slash) Historepo';
                this.statusBarItem.tooltip = 'Historepo: Disconnected - Click to initialize';
                this.statusBarItem.backgroundColor = undefined;
                break;
        }
    }

    dispose(): void {
        this.statusBarItem.dispose();
    }
}