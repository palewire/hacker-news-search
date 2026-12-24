import { afterEach, describe, expect, it, vi } from "vitest";
import {
    HackerNewsClient,
    SearchFailedError,
    normalizeUrl,
    plainText,
    toEpoch,
} from "./hn-client.js";

const ARTICLE = "https://www.example.org/world/some-story-2026-01-01/";

type Reply = Response | Error;

function json(body: unknown, status = 200): Response {
    return new Response(JSON.stringify(body), { status });
}

function story(id: number, url: string | null = ARTICLE, points = 1, extra: object = {}) {
    return {
        objectID: String(id),
        url,
        points,
        num_comments: 0,
        author: "someone",
        title: "A story",
        created_at: "2026-01-01T12:00:00Z",
        ...extra,
    };
}

function comment(id: number, text = "<p>Hello &amp; welcome") {
    return {
        objectID: String(id),
        comment_text: text,
        author: "ann",
        story_id: 99,
        story_title: "Parent",
        story_url: "https://example.org/parent",
        created_at: "2026-01-02T12:00:00Z",
    };
}

function hits(list: unknown[], extra: object = {}) {
    return { hits: list, nbPages: 1, nbHits: list.length, ...extra };
}

/** A client whose network returns queued replies in order and records each address. */
function clientWith(...replies: Reply[]) {
    const queue = [...replies];
    const addresses: string[] = [];
    const sleep = vi.fn(async () => {});
    const fetch = vi.fn(async (input: string) => {
        addresses.push(input);
        const next = queue.shift();
        if (next === undefined) {
            throw new Error("unexpected extra request");
        }
        if (next instanceof Error) {
            throw next;
        }
        return next;
    });
    return { client: new HackerNewsClient({ fetch, sleep }), addresses, sleep, fetch };
}

const params = (address: string) => Object.fromEntries(new URL(address).searchParams);

describe("helpers", () => {
    it("treats address variants as equal", () => {
        const base = normalizeUrl(ARTICLE);
        for (const variant of [
            "http://example.org/world/some-story-2026-01-01",
            "https://EXAMPLE.org/world/some-story-2026-01-01/?utm_source=x&ref=a",
            "https://www.example.org/world/some-story-2026-01-01#top",
            "  https://example.org/world/some-story-2026-01-01/  ",
        ]) {
            expect(normalizeUrl(variant)).toBe(base);
        }
        expect(normalizeUrl("https://example.org/world/Some-Story")).not.toBe(base);
        expect(normalizeUrl("https://example.org:8443/a/b")).toBe("example.org:8443/a/b");
        expect(normalizeUrl("https://example.org:443/a/b")).toBe("example.org/a/b");
    });

    it("rejects what is not a web link", () => {
        for (const bad of ["", "example.org/a", "ftp://example.org/a", "https://", "a b"]) {
            expect(() => normalizeUrl(bad)).toThrow("absolute http or https");
        }
    });

    it("turns HTML into plain text and cuts it", () => {
        expect(plainText("a &amp; b<p>c<a href='x'>d</a>&#x27;&#39;&nbsp;&bogus;")).toBe(
            "a & b\n\ncd'' &bogus;",
        );
        // Nested fragments must not rebuild a tag after one pass.
        expect(plainText("a<scr<b>ipt>alert(1)</scr</b>ipt>b")).not.toMatch(/[<>]/);
        // Hacker News writes a literal "<" as &lt;, which still comes through.
        expect(plainText("1 &lt; 2 &amp;&amp; 3 &gt; 2")).toBe("1 < 2 && 3 > 2");
        expect(plainText(null)).toBe("");
        expect(plainText("x".repeat(5000))).toHaveLength(2000);
    });

    it("reads dates as UTC", () => {
        expect(toEpoch("1970-01-02")).toBe(86_400);
        expect(toEpoch("1970-01-01T01:00:00+01:00")).toBe(0);
        expect(toEpoch("1970-01-01T00:00:10")).toBe(10);
        expect(() => toEpoch("yesterday")).toThrow("Not a date");
    });
});

describe("findArticleLinks", () => {
    it("keeps only exact matches, most points first", async () => {
        const { client } = clientWith(
            json(
                hits([
                    story(1, "http://example.org/world/some-story-2026-01-01?utm=1", 5),
                    story(2, "https://example.org/other/some-story-2026-01-01", 99),
                    story(3, ARTICLE, 20, { num_comments: 7 }),
                    story(4, null, 50),
                    story(5, "not a link", 60),
                ]),
            ),
        );
        const result = await client.findArticleLinks(ARTICLE);
        expect(result.pickups.map((p) => p.id)).toEqual(["3", "1"]);
        expect(result.pickups[0]).toMatchObject({ points: 20, comments: 7 });
        expect(result.pickups[0]?.hnUrl).toBe("https://news.ycombinator.com/item?id=3");
        expect(result.moreResults).toBe(false);
    });

    it("searches the slug only, on the url field, stories only", async () => {
        const { client, addresses } = clientWith(json(hits([])));
        await client.findArticleLinks(`${ARTICLE}?utm_source=x#y`);
        expect(params(addresses[0] ?? "")).toMatchObject({
            query: "some-story-2026-01-01",
            restrictSearchableAttributes: "url",
            tags: "story",
        });
    });

    it("sorts ties by id and flags more pages", async () => {
        const { client } = clientWith(
            json(
                hits([story(9, ARTICLE, 3), story(2, ARTICLE, 3), story(5, ARTICLE, 8)], {
                    nbPages: 3,
                }),
            ),
        );
        const result = await client.findArticleLinks(ARTICLE);
        expect(result.pickups.map((p) => p.id)).toEqual(["5", "2", "9"]);
        expect(result.moreResults).toBe(true);
    });

    it("refuses homepages without a request", async () => {
        const { client, fetch } = clientWith();
        for (const bad of ["https://example.org", "https://example.org/", "not a link"]) {
            await expect(client.findArticleLinks(bad)).rejects.toThrow();
        }
        expect(fetch).not.toHaveBeenCalled();
    });

    it("does not hide other addresses when one fails", async () => {
        const { client } = clientWith(json(hits([story(1)])), json({}, 400), json(hits([])));
        const results = await client.findManyArticleLinks([
            ARTICLE,
            "https://example.org/a/b-1",
            "nonsense",
            "https://example.org/c/d",
        ]);
        expect(results[0]).toMatchObject({ pickups: [{ id: "1" }] });
        expect(results[1]).toMatchObject({ error: "Search returned HTTP 400" });
        expect(results[2]).toMatchObject({ error: expect.stringContaining("absolute") });
        expect(results[3]).toMatchObject({ pickups: [] });
    });
});

describe("search", () => {
    it("searches stories and comments by default", async () => {
        const { client, addresses } = clientWith(json(hits([story(1), comment(2)])));
        const result = await client.search({ query: "rust" });
        expect(params(addresses[0] ?? "").tags).toBeUndefined();
        expect(addresses[0]).toContain("/search?");
        expect(result.hits.map((h) => h.kind)).toEqual(["story", "comment"]);
        expect(result.hits[1]).toMatchObject({
            text: "Hello & welcome",
            storyId: "99",
            storyTitle: "Parent",
            storyUrl: "https://example.org/parent",
        });
    });

    it("turns settings into parameters", async () => {
        const { client, addresses } = clientWith(json(hits([])));
        await client.search({
            query: "rust",
            type: "ask_hn",
            author: "pg",
            since: "1970-01-02",
            until: "1970-01-03",
            minPoints: 50,
            sort: "date",
        });
        expect(addresses[0]).toContain("/search_by_date?");
        expect(params(addresses[0] ?? "")).toMatchObject({
            tags: "ask_hn,author_pg",
            numericFilters: "created_at_i>=86400,created_at_i<=172800,points>=50",
        });
    });

    it("allows an author alone", async () => {
        const { client, addresses } = clientWith(json(hits([])));
        await client.search({ author: "dang" });
        expect(params(addresses[0] ?? "").tags).toBe("author_dang");
    });

    it("pages until the limit and says there is more", async () => {
        const page = hits(
            Array.from({ length: 100 }, (_, i) => story(i)),
            { nbPages: 5, nbHits: 500 },
        );
        const { client, addresses } = clientWith(json(page), json(page));
        const result = await client.search({ query: "x", maxResults: 150 });
        expect(result.hits).toHaveLength(150);
        expect(params(addresses[1] ?? "").page).toBe("1");
        expect(result).toMatchObject({ total: 500, moreResults: true });
    });

    it("returns a real zero when nothing matches", async () => {
        const { client } = clientWith(json(hits([], { nbHits: 0 })));
        expect(await client.search({ query: "x" })).toEqual({
            total: 0,
            hits: [],
            moreResults: false,
        });
    });

    it("keeps only stories on the named site", async () => {
        const { client, addresses } = clientWith(
            json(
                hits([
                    story(1, "https://www.example.org/a"),
                    story(2, "https://news.example.org/b"),
                    story(3, "https://notexample.org/c"),
                    story(4, "https://other.com/example.org"),
                    story(5, null),
                ]),
            ),
        );
        const result = await client.search({ domain: "Example.org" });
        expect(result.hits.map((h) => h.id)).toEqual(["1", "2"]);
        expect(params(addresses[0] ?? "")).toMatchObject({
            restrictSearchableAttributes: "url",
            tags: "story",
        });
    });

    it("combines words with a site", async () => {
        const { client, addresses } = clientWith(json(hits([])));
        await client.search({ query: "ai", domain: "example.org" });
        expect(params(addresses[0] ?? "")).toMatchObject({
            query: "ai example.org",
            restrictSearchableAttributes: "title,url",
        });
    });

    it("rejects bad settings before any request", async () => {
        const { client, fetch } = clientWith();
        const bad = [
            {},
            { query: "  " },
            { query: "x", type: "video" },
            { query: "x", sort: "hot" },
            { query: "x", since: "yesterday" },
            { query: "x", minPoints: 0 },
            { query: "x", maxResults: 0 },
            { query: "x", author: "not a user!" },
            { domain: "https://example.org" },
        ];
        for (const spec of bad) {
            await expect(client.search(spec as never)).rejects.toThrow();
        }
        expect(fetch).not.toHaveBeenCalled();
    });
});

describe("readItem", () => {
    const tree = {
        id: 10,
        type: "story",
        title: "T",
        url: "https://example.org/x",
        author: "op",
        points: 5,
        created_at: "2026-01-01T00:00:00Z",
        text: null,
        children: [
            {
                id: 11,
                author: "a",
                text: "<p>one",
                children: [{ id: 12, author: "b", text: "two", children: [] }],
            },
            { id: 13, author: null, text: null, children: [] },
            { id: 14, author: "c", text: "three", children: [] },
        ],
    };

    it("returns a flat list with depth and skips deleted comments", async () => {
        const { client } = clientWith(json(tree));
        const item = await client.readItem(10);
        expect(item.comments.map((c) => [c.id, c.depth])).toEqual([
            ["11", 1],
            ["12", 2],
            ["14", 1],
        ]);
        expect(item).toMatchObject({ title: "T", moreResults: false });
    });

    it("applies depth and count limits and says so", async () => {
        const shallow = await clientWith(json(tree)).client.readItem(10, { maxDepth: 1 });
        expect(shallow.comments.map((c) => c.id)).toEqual(["11", "14"]);
        expect(shallow.moreResults).toBe(true);
        const short = await clientWith(json(tree)).client.readItem(10, { maxComments: 1 });
        expect(short.comments).toHaveLength(1);
        expect(short.moreResults).toBe(true);
    });

    it("rejects bad ids and limits before any request", async () => {
        const { client, fetch } = clientWith();
        for (const bad of ["abc", "", "-3", "1; drop"]) {
            await expect(client.readItem(bad)).rejects.toThrow("whole number");
        }
        await expect(client.readItem(10, { maxComments: 0 })).rejects.toThrow();
        expect(fetch).not.toHaveBeenCalled();
    });
});

describe("failures never look like nothing found", () => {
    it("retries once after a rate limit", async () => {
        const { client, sleep } = clientWith(json({}, 429), json(hits([story(1)])));
        expect((await client.search({ query: "x" })).hits).toHaveLength(1);
        expect(sleep).toHaveBeenCalledTimes(1);
    });

    it("gives up after two server errors", async () => {
        const { client } = clientWith(json({}, 503), json({}, 503));
        await expect(client.search({ query: "x" })).rejects.toThrow("HTTP 503");
    });

    it("does not retry a client error", async () => {
        const { client, fetch } = clientWith(json({}, 400));
        await expect(client.search({ query: "x" })).rejects.toThrow("HTTP 400");
        expect(fetch).toHaveBeenCalledTimes(1);
    });

    it("reports an unreachable network", async () => {
        const { client } = clientWith(new Error("down"), new Error("down"));
        await expect(client.search({ query: "x" })).rejects.toThrow("could not be reached");
    });

    it("recovers from one network failure", async () => {
        const { client } = clientWith(new Error("blip"), json(hits([story(1)])));
        expect((await client.search({ query: "x" })).hits).toHaveLength(1);
    });

    it("rejects bodies that are not the expected shape", async () => {
        for (const body of [new Response("<html>blocked</html>"), json([]), json("text")]) {
            const { client } = clientWith(body);
            await expect(client.search({ query: "x" })).rejects.toBeInstanceOf(SearchFailedError);
        }
    });

    it("does not return a half-read search as complete", async () => {
        const page = hits(
            Array.from({ length: 100 }, (_, i) => story(i)),
            { nbPages: 3, nbHits: 300 },
        );
        const { client } = clientWith(json(page), json({}, 400));
        await expect(client.search({ query: "x", maxResults: 200 })).rejects.toThrow("HTTP 400");
    });

    it("stops when cancelled", async () => {
        const controller = new AbortController();
        const { client } = clientWith(new Error("aborted"));
        controller.abort(new Error("cancelled"));
        await expect(client.search({ query: "x" }, controller.signal)).rejects.toThrow("cancelled");
    });
});

describe("default network and timer", () => {
    afterEach(() => {
        vi.unstubAllGlobals();
        vi.useRealTimers();
    });

    it("uses the global fetch and a real timer when none are injected", async () => {
        vi.useFakeTimers();
        const stub = vi
            .fn()
            .mockResolvedValueOnce(json({}, 503))
            .mockResolvedValueOnce(json(hits([story(1)])));
        vi.stubGlobal("fetch", stub);
        const pending = new HackerNewsClient().search({ query: "x" });
        await vi.runAllTimersAsync();
        expect((await pending).hits).toHaveLength(1);
        expect(stub).toHaveBeenCalledTimes(2);
    });
});
