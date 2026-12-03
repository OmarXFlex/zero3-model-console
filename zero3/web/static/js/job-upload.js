import { request, segment } from "./api.js";

export async function submitJob(ctx, kind, path, data, deployment) {
  let bytes = 0;
  for (const value of data.values()) {
    if (typeof value !== "string") bytes += value.size;
  }
  const booking = await ctx.write("/api/jobs/reservations", "POST", {
    kind, bytes, deployment_id: deployment,
    source_job: data.get("source_job") || undefined, model_id: data.get("model_id") || undefined
  });
  const lease = "/api/jobs/reservations/" + segment(booking.id);
  // Waitress buffers large bodies before Flask can claim the reservation.
  const timer = setInterval(() => {
    if (!ctx.signal.aborted) void ctx.write(lease + "/renew", "POST").catch(() => {});
  }, booking.ttl_seconds * 1000 / 3);
  try {
    return await ctx.write(path, "POST", data, {"X-Job-Reservation": booking.id});
  } catch (error) {
    if (!ctx.signal.aborted) {
      const job = await ctx.get("/api/jobs/" + segment(booking.id)).catch(() => null);
      if (job) return job;
    }
    // A claimed ticket belongs to the job; DELETE only releases unused reservations.
    await request(lease, {method: "DELETE"}).catch(() => {});
    throw error;
  } finally {
    clearInterval(timer);
  }
}
