import { defineToolPlugin } from "openclaw/plugin-sdk/tool-plugin";
import { Type } from "typebox";
import { HackerNewsClient, HIT_TYPES, SORTS } from "./hn-client.js";

const client = new HackerNewsClient();

const optionalEnum = <T extends string>(values: readonly T[], description: string) =>
    Type.Optional(Type.Unsafe<T>({ type: "string", enum: [...values], description }));

export default defineToolPlugin({
    id: "hacker-news-search",
    name: "Hacker News Search",
    description:
        "Search Hacker News stories and comments, find who shared an article, and read a discussion.",
    // contracts.tools lets OpenClaw load the plugin only when one of its tools is needed.
    activation: { onStartup: false },
    tools: (tool) => [
        tool({
            name: "hn_search",
            label: "Hacker News search",
            description:
                "Search Hacker News stories and comments by words, type, author, site and dates. Read-only; needs no key.",
            parameters: Type.Object(
                {
                    query: Type.Optional(Type.String({ description: "Words to search for." })),
                    type: optionalEnum(
                        HIT_TYPES,
                        "story, comment, ask_hn, show_hn, poll or job. Default: stories and comments.",
                    ),
                    sort: optionalEnum(SORTS, "relevance (default) or date (newest first)."),
                    since: Type.Optional(
                        Type.String({
                            description: "Only items on or after this ISO 8601 date or time.",
                        }),
                    ),
                    until: Type.Optional(
                        Type.String({
                            description: "Only items on or before this ISO 8601 date or time.",
                        }),
                    ),
                    min_points: Type.Optional(
                        Type.Integer({
                            minimum: 1,
                            description: "Stories with at least this many points.",
                        }),
                    ),
                    author: Type.Optional(Type.String({ description: "A Hacker News username." })),
                    domain: Type.Optional(
                        Type.String({
                            description: "Only stories linking to this site, such as example.org.",
                        }),
                    ),
                    max_results: Type.Optional(
                        Type.Integer({
                            minimum: 1,
                            maximum: 500,
                            description: "Most results to return. Default 30.",
                        }),
                    ),
                },
                { additionalProperties: false },
            ),
            execute: async (params, _config, context) =>
                client.search(
                    {
                        query: params.query,
                        type: params.type,
                        sort: params.sort,
                        since: params.since,
                        until: params.until,
                        minPoints: params.min_points,
                        author: params.author,
                        domain: params.domain,
                        maxResults: params.max_results,
                    },
                    context.signal,
                ),
        }),
        tool({
            name: "hn_article_links",
            label: "Hacker News article links",
            description:
                "Find Hacker News stories that link to exact articles, with points and comment counts. Ignores http vs https, www, tracking parameters and trailing slashes.",
            parameters: Type.Object(
                {
                    urls: Type.Array(Type.String(), {
                        minItems: 1,
                        maxItems: 50,
                        description:
                            "Article addresses to look up. Homepages and section fronts are refused.",
                    }),
                },
                { additionalProperties: false },
            ),
            execute: async (params, _config, context) =>
                client.findManyArticleLinks(params.urls, context.signal),
        }),
        tool({
            name: "hn_item",
            label: "Hacker News item",
            description:
                "Read one Hacker News story or comment with its replies, as a flat list with depth.",
            parameters: Type.Object(
                {
                    id: Type.Integer({ minimum: 1, description: "Hacker News item number." }),
                    max_comments: Type.Optional(
                        Type.Integer({
                            minimum: 1,
                            maximum: 500,
                            description: "Most comments to return. Default 50.",
                        }),
                    ),
                    max_depth: Type.Optional(
                        Type.Integer({
                            minimum: 1,
                            maximum: 20,
                            description: "Deepest reply level. Default 3.",
                        }),
                    ),
                },
                { additionalProperties: false },
            ),
            execute: async (params, _config, context) =>
                client.readItem(
                    params.id,
                    { maxComments: params.max_comments, maxDepth: params.max_depth },
                    context.signal,
                ),
        }),
    ],
});
