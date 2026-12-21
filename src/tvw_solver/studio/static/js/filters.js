// The disagreement / unknown / low-confidence filters, and what counts as a disagreement.

export const FILTERS = {
  all: "All cells",
  disagree: "Only disagreements",
  unknown: "Only unknown (detector)",
  low: "Only low confidence",
};

/**
 * The label and the detector disagree: a labelled cell whose detector label differs (a detector
 * `unknown` counts as a disagreement with any label).
 * @param {string|undefined} label @param {{label: string}|null} det
 */
export function disagrees(label, det) {
  return label !== undefined && det !== null && det.label !== label;
}

/**
 * @param {string} filter a key of FILTERS
 * @param {number} lowBelow confidence under which a detection is "low"
 * @param {{det: {label:string, confidence:number}|null}} cell
 * @param {string|undefined} label the cell's current label
 */
export function passes(filter, lowBelow, cell, label) {
  switch (filter) {
    case "disagree":
      return disagrees(label, cell.det);
    case "unknown":
      return cell.det?.label === "unknown";
    case "low":
      return cell.det !== null && cell.det.confidence < lowBelow;
    default:
      return true;
  }
}
