import { getToolPluginMetadata } from "openclaw/plugin-sdk/tool-plugin";
import { describe, expect, it } from "vitest";
import entry from "./index.js";

describe("hacker-news-search plugin", () => {
    it("declares its three tools", () => {
        const names = getToolPluginMetadata(entry)?.tools.map((tool) => tool.name);
        expect(names).toEqual(["hn_search", "hn_article_links", "hn_item"]);
    });
});
