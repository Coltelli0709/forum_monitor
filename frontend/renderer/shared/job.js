import { api } from "./api.js";

export function collectionJob(endpoint, update) {
  let ticket;
  let stopping = false;
  const inProgress = (status) => status.state === "running" || status.state === "stopping";

  async function wait(status) {
    update(status);
    while (inProgress(status)) {
      await new Promise((resolve) => setTimeout(resolve, 400));
      status = await api(endpoint + "/job");
      update(status);
    }
    if (status.state === "error") throw new Error(status.message || "采集失败");
    return status.result ?? null;
  }

  async function run(body) {
    stopping = false;
    ticket = api(endpoint + "/start", { method: "POST", body });
    try {
      return await wait(await ticket);
    } finally {
      ticket = undefined;
    }
  }

  async function stop() {
    if (stopping) return;
    stopping = true;
    try {
      await ticket;
      update(await api(endpoint + "/stop", { method: "POST" }));
    } finally {
      stopping = false;
    }
  }

  async function resume() {
    const status = await api(endpoint + "/job");
    return !ticket && inProgress(status) ? wait(status) : null;
  }

  return { run, stop, resume };
}
