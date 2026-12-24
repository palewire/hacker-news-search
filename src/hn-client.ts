/** Read-only client for the public Hacker News search at hn.algolia.com. */

const API = "https://hn.algolia.com/api/v1";
const HN_ITEM = "https://news.ycombinator.com/item?id=";
const PAGE_SIZE = 100;
const TEXT_LIMIT = 2000;
const TIMEOUT_MS = 20_000;
const RETRY_PAUSE_MS = 2000;
const CALL_PAUSE_MS = 200;

export const DEFAULT_RESULTS = 30;
export const HARD_RESULTS = 500;
export const DEFAULT_COMMENTS = 50;
export const HARD_COMMENTS = 500;
export const HIT_TYPES = ["story", "comment", "ask_hn", "show_hn", "poll", "job"] as const;
export const SORTS = ["relevance", "date"] as const;

export type HitType = (typeof HIT_TYPES)[number];
export type SortOrder = (typeof SORTS)[number];

/** One story or comment from a search. */
export type Hit = {
    id: string;
    kind: "story" | "comment";
    author: string;
    createdAt: string;
    hnUrl: string;
    title: string;
    url: string;
    points: number;
    comments: number;
    text: string;
    storyId: string;
    storyTitle: string;
    storyUrl: string;
};

/** Settings for a keyword, author, date or site search. */
export type SearchSpec = {
    query?: string;
    type?: HitType;
    sort?: SortOrder;
    since?: string;
    until?: string;
    minPoints?: number;
    author?: string;
    domain?: string;
    maxResults?: number;
};

export type SearchResult = {
    total: number;
    hits: Hit[];
    moreResults: boolean;
};

export type ArticleLinks = {
    url: string;
    pickups: Hit[];
    moreResults: boolean;
};

export type ArticleLinksFailure = { url: string; error: string };

export type HnComment = {
    id: string;
    depth: number;
    author: string;
    createdAt: string;
    text: string;
    hnUrl: string;
};

export type HnItem = {
    id: string;
    kind: string;
    title: string;
    url: string;
    author: string;
    points: number;
    createdAt: string;
    text: string;
    hnUrl: string;
    comments: HnComment[];
    moreResults: boolean;
};

/** A lookup that could not be completed, so "nothing found" would be false. */
export class SearchFailedError extends Error {
    constructor(message: string, options?: ErrorOptions) {
        super(message, options);
        this.name = "SearchFailedError";
    }
}

type Json = Record<string, unknown>;
type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

export type ClientOptions = {
    fetch?: FetchLike;
    sleep?: (ms: number) => Promise<void>;
};

const ENTITIES: Record<string, string> = {
    amp: "&",
    lt: "<",
    gt: ">",
    quot: '"',
    apos: "'",
    nbsp: " ",
};

function asRecord(value: unknown): Json {
    return value !== null && typeof value === "object" ? (value as Json) : {};
}

function str(value: unknown): string {
    return typeof value === "string" ? value : "";
}

function num(value: unknown): number {
    return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Turn Hacker News's HTML text into plain text, cut to a limit. */
export function plainText(text: unknown): string {
    if (typeof text !== "string" || text === "") {
        return "";
    }
    let stripped = text.replace(/<br\s*\/?>/gi, "\n").replace(/<p>/gi, "\n\n");
    // Strip tags until none are left, so nested fragments such as "<scr<b>ipt>"
    // cannot rebuild a tag after one pass.
    for (let previous = ""; previous !== stripped;) {
        previous = stripped;
        stripped = stripped.replace(/<[^>]*>/g, "");
    }
    stripped = stripped.replace(/[<>]/g, "");
    const decoded = stripped.replace(/&(#x[0-9a-f]+|#\d+|[a-z]+);/gi, (match, body: string) => {
        if (body.startsWith("#x") || body.startsWith("#X")) {
            return String.fromCodePoint(Number.parseInt(body.slice(2), 16));
        }
        if (body.startsWith("#")) {
            return String.fromCodePoint(Number.parseInt(body.slice(1), 10));
        }
        return ENTITIES[body.toLowerCase()] ?? match;
    });
    return decoded.trim().slice(0, TEXT_LIMIT);
}

/**
 * Reduce an address to a form that can be compared: no scheme, no leading
 * `www.`, no query or fragment, no trailing slash, lowercase host.
 *
 * @throws If the text is not an absolute http or https address.
 */
export function normalizeUrl(url: string): string {
    const text = url.trim();
    let parsed: URL;
    try {
        parsed = new URL(text);
    } catch {
        throw new Error("Expected an absolute http or https link");
    }
    if (
        (parsed.protocol !== "http:" && parsed.protocol !== "https:") ||
        !parsed.hostname ||
        /\s/.test(text)
    ) {
        throw new Error("Expected an absolute http or https link");
    }
    const host = parsed.host.toLowerCase().replace(/^www\./, "");
    return `${host}${parsed.pathname.replace(/\/+$/, "")}`;
}

/** Read an ISO 8601 date or time as whole seconds since 1970, in UTC. */
export function toEpoch(stamp: string): number {
    const text = stamp.trim();
    const hasZone = /(?:z|[+-]\d{2}:?\d{2})$/i.test(text);
    const isDateTime = /^\d{4}-\d{2}-\d{2}[t ]/i.test(text);
    const millis = Date.parse(isDateTime && !hasZone ? `${text}Z` : text);
    if (Number.isNaN(millis)) {
        throw new Error(`Not a date or time: ${stamp}`);
    }
    return Math.floor(millis / 1000);
}

function countOrDefault(
    value: number | undefined,
    fallback: number,
    hard: number,
    name: string,
): number {
    if (value === undefined) {
        return fallback;
    }
    if (!Number.isInteger(value) || value < 1) {
        throw new Error(`${name} must be a whole number of 1 or more`);
    }
    return Math.min(value, hard);
}

function toHit(raw: Json): Hit {
    const id = String(raw.objectID ?? "");
    const isComment = raw.comment_text !== undefined && raw.comment_text !== null;
    return {
        id,
        kind: isComment ? "comment" : "story",
        author: str(raw.author),
        createdAt: str(raw.created_at),
        hnUrl: `${HN_ITEM}${id}`,
        title: str(raw.title),
        url: str(raw.url),
        points: num(raw.points),
        comments: num(raw.num_comments),
        text: plainText(isComment ? raw.comment_text : raw.story_text),
        storyId: isComment && raw.story_id ? String(raw.story_id) : "",
        storyTitle: isComment ? str(raw.story_title) : "",
        storyUrl: isComment ? str(raw.story_url) : "",
    };
}

/** Searches Hacker News stories and comments by words, link, site, author or date. */
export class HackerNewsClient {
    private readonly doFetch: FetchLike;
    private readonly sleep: (ms: number) => Promise<void>;

    constructor(options: ClientOptions = {}) {
        this.doFetch = options.fetch ?? ((input, init) => fetch(input, init));
        this.sleep = options.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
    }

    /** Fetch JSON, retrying once on a rate limit, server error or network failure. */
    private async getJson(address: string, signal?: AbortSignal): Promise<Json> {
        for (const attempt of [1, 2]) {
            const timeout = AbortSignal.timeout(TIMEOUT_MS);
            let response: Response;
            try {
                response = await this.doFetch(address, {
                    headers: {
                        "User-Agent": "openclaw-hacker-news-search",
                        Accept: "application/json",
                    },
                    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
                });
            } catch (error) {
                signal?.throwIfAborted();
                if (attempt === 1) {
                    await this.sleep(RETRY_PAUSE_MS);
                    continue;
                }
                throw new SearchFailedError("Search could not be reached", { cause: error });
            }
            if (!response.ok) {
                if (attempt === 1 && [429, 500, 502, 503, 504].includes(response.status)) {
                    await this.sleep(RETRY_PAUSE_MS);
                    continue;
                }
                throw new SearchFailedError(`Search returned HTTP ${response.status}`);
            }
            let data: unknown;
            try {
                data = await response.json();
            } catch (error) {
                throw new SearchFailedError("Search returned something other than JSON", {
                    cause: error,
                });
            }
            if (data === null || typeof data !== "object" || Array.isArray(data)) {
                throw new SearchFailedError("Search returned an unexpected shape");
            }
            return data as Json;
        }
        throw new SearchFailedError("Search failed");
    }

    /**
     * Find stories that link to one article, keeping only exact matches.
     *
     * Hacker News search matches words, not whole addresses, and finds nothing
     * for an address with `http://` or tracking parameters. This searches on the
     * last path segment, then keeps hits whose cleaned address equals the target.
     */
    async findArticleLinks(articleUrl: string, signal?: AbortSignal): Promise<ArticleLinks> {
        const target = normalizeUrl(articleUrl);
        const slug = target.slice(target.lastIndexOf("/") + 1);
        if (!target.includes("/") || !slug) {
            throw new Error("Needs an article address with a path, not a homepage");
        }
        const query = new URLSearchParams({
            query: slug,
            tags: "story",
            restrictSearchableAttributes: "url",
            hitsPerPage: "50",
        });
        const data = await this.getJson(`${API}/search?${query}`, signal);
        const hits: Hit[] = [];
        for (const item of Array.isArray(data.hits) ? data.hits : []) {
            const raw = asRecord(item);
            const link = str(raw.url);
            if (!link) {
                continue;
            }
            try {
                if (normalizeUrl(link) === target) {
                    hits.push(toHit(raw));
                }
            } catch {
                // A stored address that is not a web link cannot match.
            }
        }
        hits.sort((a, b) => b.points - a.points || a.id.localeCompare(b.id));
        return { url: articleUrl, pickups: hits, moreResults: num(data.nbPages) > 1 };
    }

    /** Look up several articles. A failure on one never hides the others. */
    async findManyArticleLinks(
        urls: string[],
        signal?: AbortSignal,
    ): Promise<Array<ArticleLinks | ArticleLinksFailure>> {
        const results: Array<ArticleLinks | ArticleLinksFailure> = [];
        for (const url of urls) {
            try {
                results.push(await this.findArticleLinks(url, signal));
            } catch (error) {
                signal?.throwIfAborted();
                results.push({
                    url,
                    error: error instanceof Error ? error.message : String(error),
                });
            }
            await this.sleep(CALL_PAUSE_MS);
        }
        return results;
    }

    /** Search stories or comments. */
    async search(spec: SearchSpec, signal?: AbortSignal): Promise<SearchResult> {
        const query = (spec.query ?? "").trim();
        if (!query && !spec.author && !spec.domain) {
            throw new Error("Give a query, an author or a domain");
        }
        if (spec.type !== undefined && !HIT_TYPES.includes(spec.type)) {
            throw new Error(`type must be one of ${HIT_TYPES.join(", ")}`);
        }
        const sort = spec.sort ?? "relevance";
        if (!SORTS.includes(sort)) {
            throw new Error("sort must be relevance or date");
        }
        const limit = countOrDefault(spec.maxResults, DEFAULT_RESULTS, HARD_RESULTS, "maxResults");
        const tags: string[] = [];
        const filters: string[] = [];
        if (spec.type) {
            tags.push(spec.type);
        }
        if (spec.author !== undefined) {
            if (!/^[A-Za-z0-9_-]{2,15}$/.test(spec.author)) {
                throw new Error("author must be a Hacker News username");
            }
            tags.push(`author_${spec.author}`);
        }
        if (spec.since) {
            filters.push(`created_at_i>=${toEpoch(spec.since)}`);
        }
        if (spec.until) {
            filters.push(`created_at_i<=${toEpoch(spec.until)}`);
        }
        if (spec.minPoints !== undefined) {
            filters.push(`points>=${countOrDefault(spec.minPoints, 1, 10_000_000, "minPoints")}`);
        }
        const params: Record<string, string> = {
            query,
            hitsPerPage: String(Math.min(PAGE_SIZE, limit)),
        };
        if (tags.length) {
            params.tags = tags.join(",");
        }
        if (filters.length) {
            params.numericFilters = filters.join(",");
        }
        let site = "";
        if (spec.domain !== undefined) {
            if (!/^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/.test(spec.domain.trim())) {
                throw new Error("domain should look like example.org");
            }
            site = spec.domain
                .trim()
                .toLowerCase()
                .replace(/^www\./, "");
            params.query = `${query} ${site}`.trim();
            params.restrictSearchableAttributes = query ? "title,url" : "url";
            params.tags ??= "story";
        }
        const endpoint = sort === "date" ? "search_by_date" : "search";
        const hits: Hit[] = [];
        let total = 0;
        let page = 0;
        let pages = 0;
        while (hits.length < limit) {
            const qs = new URLSearchParams({ ...params, page: String(page) });
            const data = await this.getJson(`${API}/${endpoint}?${qs}`, signal);
            const rawHits = Array.isArray(data.hits) ? data.hits : [];
            total = num(data.nbHits);
            pages = num(data.nbPages);
            for (const item of rawHits) {
                const raw = asRecord(item);
                if (site) {
                    let host: string;
                    try {
                        host = normalizeUrl(str(raw.url)).split("/")[0] ?? "";
                    } catch {
                        continue;
                    }
                    if (host !== site && !host.endsWith(`.${site}`)) {
                        continue;
                    }
                }
                hits.push(toHit(raw));
            }
            page += 1;
            if (rawHits.length === 0 || page >= pages) {
                break;
            }
            await this.sleep(CALL_PAUSE_MS);
        }
        const shown = hits.slice(0, limit);
        const moreResults = site ? page < pages || hits.length > limit : total > shown.length;
        return { total, hits: shown, moreResults };
    }

    /** Read one story or comment with its replies, as a flat list with depth. */
    async readItem(
        itemId: number | string,
        options: { maxComments?: number; maxDepth?: number } = {},
        signal?: AbortSignal,
    ): Promise<HnItem> {
        if (!/^\d+$/.test(String(itemId))) {
            throw new Error("item must be a whole number");
        }
        const limit = countOrDefault(
            options.maxComments,
            DEFAULT_COMMENTS,
            HARD_COMMENTS,
            "maxComments",
        );
        const depth = countOrDefault(options.maxDepth, 3, 20, "maxDepth");
        const data = await this.getJson(`${API}/items/${Number(itemId)}`, signal);
        const comments: HnComment[] = [];
        let leftOut = false;
        const walk = (children: unknown, level: number): void => {
            for (const child of Array.isArray(children) ? children : []) {
                const raw = asRecord(child);
                if (raw.author === null && !raw.text) {
                    continue;
                }
                if (comments.length >= limit || level > depth) {
                    leftOut = true;
                    continue;
                }
                comments.push({
                    id: String(raw.id),
                    depth: level,
                    author: str(raw.author),
                    createdAt: str(raw.created_at),
                    text: plainText(raw.text),
                    hnUrl: `${HN_ITEM}${String(raw.id)}`,
                });
                walk(raw.children, level + 1);
            }
        };
        walk(data.children, 1);
        return {
            id: String(data.id),
            kind: str(data.type),
            title: str(data.title),
            url: str(data.url),
            author: str(data.author),
            points: num(data.points),
            createdAt: str(data.created_at),
            text: plainText(data.text),
            hnUrl: `${HN_ITEM}${String(data.id)}`,
            comments,
            moreResults: leftOut,
        };
    }
}
