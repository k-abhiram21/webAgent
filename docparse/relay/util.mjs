import {createHash} from "node:crypto";
export function prettyJSON(value) {
    if (value === undefined)
        return "undefined";
    try {
        return JSON.stringify(value, null, 2);
    }
    catch {
        return String(value);
    }
}
/** SHA-1 hex digest (used for stable fingerprints). */
export function sha1(value) {
    return createHash("sha1").update(value).digest("hex");
}
