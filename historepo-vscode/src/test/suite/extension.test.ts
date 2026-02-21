import * as assert from "assert";
import * as vscode from "vscode";

describe("Extension", () => {
  it("activates successfully", async () => {
    const extension = vscode.extensions.getExtension(
      "portcullis.portcullis-vscode"
    );

    assert.ok(extension, "Extension was not found");

    await extension!.activate();

    assert.strictEqual(extension!.isActive, true);
  });
});
