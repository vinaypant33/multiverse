// Why the browser refuses to send the form of an element, field by field.
function (id) {
  const mv = globalThis.multiverse;
  const form = mv.get(id)?.closest("form");
  if (!form || form.noValidate) return [];
  return [...form.elements]
    .filter((field) => field.willValidate && !field.validity.valid)
    .slice(0, 8)
    .map((field) => ({ name: mv.describe(field).name, problem: mv.clean(field.validationMessage) }));
}
