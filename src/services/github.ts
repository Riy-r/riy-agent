/**
 * github.ts
 * ---------------------------------------------------------------------------
 * Reads the latest commits of the project repository so the agent can answer
 * questions like "what was the last commit?". The repo is public, so no
 * token is needed. Results are cached for a few minutes to stay well within
 * GitHub's unauthenticated rate limit.
 */

import { GITHUB_REPO } from "@/constants/config";

const CACHE_MS = 5 * 60 * 1000;
let cache: { at: number; text: string } | null = null;

/** Phrases that mean the user is asking about the repository. */
const REPO_QUESTION = /commit|repo|repositor|github|مستودع|كوميت|آخر تعديل|اخر تعديل|المشروع/i;

export function isRepoQuestion(text: string): boolean {
  return REPO_QUESTION.test(text);
}

/** Returns a short plain-text list of the 5 latest commits, or null on failure. */
export async function getRecentCommits(): Promise<string | null> {
  if (cache && Date.now() - cache.at < CACHE_MS) return cache.text;

  try {
    const response = await fetch(
      `https://api.github.com/repos/${GITHUB_REPO}/commits?per_page=5`,
      { headers: { Accept: "application/vnd.github+json" } }
    );
    if (!response.ok) return null;

    const commits = (await response.json()) as {
      sha: string;
      html_url: string;
      commit: { message: string; author: { name: string; date: string } };
    }[];
    if (!Array.isArray(commits) || commits.length === 0) return null;

    const text = commits
      .map((c) => {
        const title = c.commit.message.split("\n")[0];
        const date = c.commit.author.date.slice(0, 10);
        return `- ${c.sha.slice(0, 7)} (${date}) by ${c.commit.author.name}: ${title} ${c.html_url}`;
      })
      .join("\n");

    cache = { at: Date.now(), text };
    return text;
  } catch {
    return null; // The agent still answers, just without live repo data.
  }
}
