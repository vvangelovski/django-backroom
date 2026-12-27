// Runs one of our scripts without a browser, to test what it works out rather than what it
// shows. The browser tests in tests/e2e do the rest.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SCRIPTS = "src/backroom/static/backroom";

class Controller {}
class ComboboxController extends Controller {}
class InlineController extends Controller {}

// Answers the functions of a script by name, and the controllers it registers. Scripts keep
// their functions to themselves, so this adds a line at their end that hands them over.
export function load(
  path,
  names = [],
  { language = "en-US", base = ComboboxController, inline = InlineController } = {},
) {
  const controllers = {};
  const application = {
    dispatcher: {},
    register: (name, controller) => {
      controllers[name] = controller;
    },
  };
  const listens = { addEventListener() {} };
  const window = {
    ...listens,
    Stimulus: { Controller, Application: { start: () => application } },
    // What a script finds that the ones before it left there.
    Backroom: {
      application,
      ComboboxController: base,
      InlineController: inline,
      cropping: {},
      pictures: {},
    },
    Turbo: { StreamActions: {} },
    location: { href: "https://shop.example/admin/" },
  };
  const found = {};
  const globals = {
    window,
    found,
    document: { ...listens, referrer: "" },
    // Browsers have their own language as the default, and Node that of the system.
    Intl: Object.create(Intl, {
      DateTimeFormat: { value: Intl.DateTimeFormat.bind(null, language) },
    }),
    navigator: {},
    sessionStorage: { getItem: () => null, removeItem() {} },
    CSS: { escape: (text) => text },
    Stimulus: window.Stimulus,
    Backroom: window.Backroom,
  };
  const file = path.includes("/") ? path : `${SCRIPTS}/${path}`;
  const code = readFileSync(file, "utf8");
  const end = code.lastIndexOf("})();");
  const isWrapped = end >= 0;
  if (!isWrapped && names.length) throw new Error(`${file} has no functions of its own`);
  const open = isWrapped
    ? `${code.slice(0, end)}Object.assign(found, { ${names.join(", ")} });\n${code.slice(end)}`
    : code;
  vm.runInNewContext(open, globals, { filename: file });
  return { ...found, controllers, Backroom: window.Backroom };
}

// What comes from there has other prototypes than what's written in a test.
export const plain = (value) => JSON.parse(JSON.stringify(value));
