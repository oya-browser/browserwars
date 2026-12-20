// Coordinate a single main release. Never infer an upload ID from whichever Worker version is newest.
const API = "browserwars-api-prod";
const WEB = "browserwars-web-prod";
const ORDER = [API, WEB];
const DOMAINS = ["browserwars.ai", "www.browserwars.ai"];
const FULL_TRAFFIC = 100;
const RECHECK_MS = [1_000, 2_000, 4_000, 8_000];
const VERSION = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

/** There is no safe single rollback target when a deployment already splits traffic. */
function current(worker, release) {
  const { versions } = release.status(worker);
  if (versions?.length !== 1 || versions[0].percentage !== FULL_TRAFFIC || !VERSION.test(versions[0].version_id)) {
    throw new Error(`Expected one active version for ${worker}`);
  }
  return versions[0].version_id;
}

/** Match the CLI's structured upload receipt to this exact Worker and environment. */
function stage(worker, release) {
  const before = current(worker, release);
  const uploads = release.upload(worker).filter(row => row.type === "version-upload");
  const [row] = uploads;
  if (uploads.length !== 1 || row.worker_name !== worker || row.wrangler_environment !== "prod" ||
      !VERSION.test(row.version_id) || row.version_id === before) {
    throw new Error(`Invalid version receipt for ${worker}`);
  }
  release.note(`${worker} | Previous ${before} | Uploaded ${row.version_id}`);
  return { worker, before, next: row.version_id };
}

/** A rendered report cannot establish which private API the frontend will call. */
function checkBinding(release, web) {
  const version = release.view(WEB, web.next);
  const bindings = version.resources?.bindings?.filter(b => b.name === "API");
  if (version.id !== web.next || bindings?.length !== 1 ||
      bindings[0].type !== "service" || bindings[0].service !== API) {
    throw new Error("The uploaded website must bind to the production API");
  }
}

function activate(release, worker, id) {
  release.deploy(worker, id);
  try {
    if (current(worker, release) !== id) throw new Error(`Could not verify ${worker} deployment`);
  } catch (error) {
    error.uncertain = true;
    throw error;
  }
  release.note(`Active ${worker} ${id}`);
}

/** A previous ID after activation can be a stale read. Require evidence of ownership before recovery. */
async function reconcile(release, { worker, before, confirmed }, uncertain) {
  let active = current(worker, release);
  if (!confirmed && !uncertain) return active;
  for (const delay of RECHECK_MS) {
    if (active !== before) return active;
    await release.wait(delay);
    active = current(worker, release);
  }
  if (active === before) throw new Error(`Unconfirmed ${worker} write. Check traffic before restoring.`);
  return active;
}

function verifyVersions(release, expected) {
  for (const { worker, next } of expected) {
    if (current(worker, release) !== next) throw new Error(`${worker} changed externally. Check traffic before restoring.`);
  }
}

/** Verify ownership of previously activated Workers before starting a web-first restoration. */
async function restore(release, attempted, uncertain) {
  verifyVersions(release, attempted.slice(0, -1));
  for (const item of attempted.reverse()) {
    const { worker, next, before } = item;
    const id = await reconcile(release, item, uncertain);
    if (id === before) continue;
    if (id !== next) throw new Error(`${worker} changed externally. Check traffic before restoring.`);
    activate(release, worker, before);
  }
}

/** A queued commit may be superseded during the build or the two uploads. */
export async function publish(release) {
  await release.checkHead();
  const staged = ORDER.map(worker => stage(worker, release));
  checkBinding(release, staged.at(-1));
  await release.checkHead();
  const attempted = [];
  try {
    for (const item of staged) {
      if (current(item.worker, release) !== item.before) throw new Error("Production changed during upload");
      attempted.push(item);
      activate(release, item.worker, item.next);
      item.confirmed = true;
    }
    release.routes(WEB);
    for (const domain of DOMAINS) await release.probe(domain);
    verifyVersions(release, staged);
  } catch (error) {
    release.note("Deployment failed. Checking previous Worker versions.");
    await restore(release, attempted, error.uncertain);
    throw error;
  }
}
