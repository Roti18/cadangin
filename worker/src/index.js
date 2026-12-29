export default {
  async scheduled(controller, env, ctx) {
    const url = `https://api.github.com/repos/${env.GITHUB_REPO}/actions/workflows/${env.WORKFLOW_FILE}/dispatches`;
    const response = await fetch(url, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "cadangin-trigger",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: env.GITHUB_REF }),
    });

    if (!response.ok) {
      const body = await response.text();
      console.error(JSON.stringify({ event: "dispatch_failed", status: response.status, body }));
      throw new Error(`GitHub dispatch failed: ${response.status}`);
    }

    console.log(JSON.stringify({ event: "dispatch_ok", status: response.status }));
  },

  async fetch(request, env) {
    return new Response("cadangin trigger: OK\n", {
      status: 200,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  },
};
