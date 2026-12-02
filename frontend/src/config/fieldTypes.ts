/**
 * SINGLE SOURCE OF TRUTH for field type metadata.
 *
 * Every property that varies by field type - Vue component, layout behaviour,
 * Frappe fieldtype mapping, boolean/date semantics - lives here. Nothing else
 * in the frontend should hardcode field-type-specific logic; import from this
 * file and derive from the registry instead.
 *
 * The `Fieldtype` enum itself is auto-generated from `form_field.json` via
 * frappe-types, so the JSON is the ground truth for the list of valid names.
 * This registry owns everything that can't be auto-generated.
 *
 * To add a new field type:
 *   1. Add the option to `form_field.json`
 *      → `DF.Literal` (Python) and `Fieldtype` (TS) regenerate automatically.
 *   2. TypeScript will error in FIELD_TYPE_DEFINITIONS below until you add an entry.
 *   3. Add a matching entry to `FORM_TO_FRAPPE_FIELDTYPE` in `form_field.py`.
 *   4. Create a Vue component if the type needs a new input widget.
 */

import { defineAsyncComponent, type Component } from "vue";
import Currency from "@/components/fields/Currency.vue";
import Language from "@/components/fields/Language.vue";
import NumberField from "@/components/fields/Number.vue";
import SearchSelect from "@/components/fields/SearchSelect.vue";
import {
  Checkbox,
  DatePicker,
  DateRangePicker,
  DateTimePicker,
  Password,
  Switch,
  Textarea,
  TimePicker,
  FormControl,
} from "frappe-ui";
import {
  AlignLeft,
  AtSign,
  Banknote,
  Calendar,
  CalendarClock,
  CalendarRange,
  Clock,
  Hash,
  Heading1,
  Heading2,
  Heading3,
  KeyRound,
  Languages,
  Link2,
  Link as LinkIcon,
  List,
  ListChecks,
  CircleDot,
  ShieldCheck,
  MailCheck,
  Paperclip,
  Phone as PhoneIcon,
  Pilcrow,
  SeparatorHorizontal,
  SquareCheck,
  Star,
  Table as TableIcon,
  ToggleRight,
  Type,
} from "@lucide/vue";
import Attachment from "@/components/fields/Attachment.vue";
import Heading from "@/components/fields/Heading.vue";
import Paragraph from "@/components/fields/Paragraph.vue";
import Radio from "@/components/fields/Radio.vue";
import Consent from "@/components/fields/Consent.vue";
import Subscriptions from "@/components/fields/Subscriptions.vue";
import PageBreak from "@/components/fields/PageBreak.vue";
import Multiselect from "@/components/fields/multiselect/Multiselect.vue";
import MultiselectBuilderExtras from "@/components/fields/multiselect/MultiselectBuilderExtras.vue";
import Phone from "@/components/fields/Phone.vue";
import Rating from "@/components/fields/Rating.vue";
import Table from "@/components/fields/Table.vue";
import TableBuilderExtras from "@/components/fields/table/TableBuilderExtras.vue";

// Heavy, rarely-rendered widgets load on demand. TextEditor pulls in the whole
// ProseMirror/tiptap stack, which the sidebar, dashboard and submission list
// were all paying for despite never rendering a rich-text field.
const TextEditorAsync = defineAsyncComponent(
  () => import("@/components/fields/TextEditor.vue")
);
import { Fieldtype } from "@/types/FormsPro/form_field.types";

export { Fieldtype };

/**
 * Controls how FieldRenderer positions the label relative to the input widget.
 *
 * - "default"           label on top, input below, description at the bottom
 * - "inline"            input first, label to the right (Switch, Checkbox)
 * - "description-first" label on top, description below label, input at the bottom (Text Editor)
 * - "custom"            the component handles its own full layout (Table)
 */
export type FieldLayout =
  | "default"
  | "inline"
  | "description-first"
  | "custom"
  | "heading"
  | "page-break"
  | "paragraph"
  | "consent";

export type FieldTypeDefinition = {
  /** Canonical name - must match a Fieldtype enum value */
  name: Fieldtype;
  /** Vue component used to render this field in input mode */
  component: Component;
  /** Lucide icon used in the Add Fields palette */
  icon: Component;
  /** Default props forwarded to the component */
  props: Record<string, unknown>;
  /** How FieldRenderer lays out the label relative to the input */
  layout: FieldLayout;
  /** Frappe fieldtype to use when syncing this field to a DocType */
  frappeFieldtype: string;
  /** Override the `options` value on the Frappe CustomField (e.g. "Email" for Data fields) */
  frappeOptions?: string;
  /** True for Switch / Checkbox - affects conditional logic evaluation and display */
  isBoolean: boolean;
  /** True for Date / DateTime / DateRange / TimePicker - affects display formatting */
  isDate: boolean;
  /**
   * Optional component rendered below the input widget when the form builder
   * is in edit mode. Receives `:field` (the field object) and emits `update:field`.
   * Use for builder-only controls like "Add Option".
   */
  builderExtras?: Component;
};

export const FIELD_TYPE_DEFINITIONS: FieldTypeDefinition[] = [
  {
    name: Fieldtype.ATTACH,
    component: Attachment,
    icon: Paperclip,
    // Allowed types, size and count come from the field's settings (FB-17).
    props: {},
    layout: "custom",
    frappeFieldtype: "Attach",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.DATA,
    component: FormControl,
    icon: Type,
    props: { type: "text", variant: "outline" },
    layout: "default",
    frappeFieldtype: "Data",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.NUMBER,
    component: NumberField,
    icon: Hash,
    props: {},
    layout: "default",
    frappeFieldtype: "Int",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.EMAIL,
    component: FormControl,
    icon: AtSign,
    props: { type: "email", variant: "outline" },
    layout: "default",
    frappeFieldtype: "Data",
    frappeOptions: "Email",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.DATE,
    component: DatePicker,
    icon: Calendar,
    props: { variant: "outline", clearable: true, format: "D MMM YYYY" },
    layout: "default",
    frappeFieldtype: "Date",
    isBoolean: false,
    isDate: true,
  },
  {
    name: Fieldtype.DATE_TIME,
    component: DateTimePicker,
    icon: CalendarClock,
    props: {
      format: "DD MMM YYYY, hh:mm A",
      clearable: true,
      variant: "outline",
    },
    layout: "default",
    frappeFieldtype: "Datetime",
    isBoolean: false,
    isDate: true,
  },
  {
    name: Fieldtype.DATE_RANGE,
    component: DateRangePicker,
    icon: CalendarRange,
    props: { clearable: true, variant: "outline", format: "DD MMM 'YY" },
    layout: "default",
    frappeFieldtype: "Data",
    isBoolean: false,
    isDate: true,
  },
  {
    name: Fieldtype.TIME_PICKER,
    component: TimePicker,
    icon: Clock,
    props: { variant: "outline", use12Hour: true, clearable: true },
    layout: "default",
    frappeFieldtype: "Time",
    isBoolean: false,
    isDate: true,
  },
  {
    name: Fieldtype.PASSWORD,
    component: Password,
    icon: KeyRound,
    props: { variant: "outline" },
    layout: "default",
    frappeFieldtype: "Password",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.SELECT,
    component: SearchSelect,
    icon: List,
    props: {},
    layout: "default",
    frappeFieldtype: "Select",
    isBoolean: false,
    isDate: false,
  },
  {
    // Stored as a language code via a Link to Frappe's Language doctype, the
    // same way User.language works.
    name: Fieldtype.LANGUAGE,
    component: Language,
    icon: Languages,
    props: {},
    layout: "default",
    frappeFieldtype: "Link",
    isBoolean: false,
    isDate: false,
  },
  {
    // Frappe's own Currency type: stored with its scale and formatted per the
    // site's currency settings in the desk, with symbol prefix and thousands formatting.
    name: Fieldtype.CURRENCY,
    component: Currency,
    icon: Banknote,
    props: { variant: "outline" },
    layout: "default",
    frappeFieldtype: "Currency",
    isBoolean: false,
    isDate: false,
  },
  {
    // Frappe stores a URL as Data with options "URL"; the browser gives us
    // keyboard and validation affordances for free with type="url".
    name: Fieldtype.URL,
    component: FormControl,
    icon: LinkIcon,
    props: { type: "url", variant: "outline" },
    layout: "default",
    frappeFieldtype: "Data",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.PHONE,
    component: Phone,
    icon: PhoneIcon,
    props: { variant: "outline" },
    layout: "default",
    frappeFieldtype: "Phone",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.SWITCH,
    component: Switch,
    icon: ToggleRight,
    props: {},
    layout: "inline",
    frappeFieldtype: "Check",
    isBoolean: true,
    isDate: false,
  },
  {
    name: Fieldtype.TEXTAREA,
    component: Textarea,
    icon: AlignLeft,
    props: { variant: "outline" },
    layout: "default",
    frappeFieldtype: "Text",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.TEXT_EDITOR,
    component: TextEditorAsync,
    icon: Pilcrow,
    props: {
      editorClass:
        "bg-surface-white w-full rounded-b form-description border rounded-b min-h-24",
      fixedMenu: true,
      bubbleMenu: false,
      starterkitOptions: { heading: { levels: [1, 2, 3, 4, 5, 6] } },
    },
    layout: "description-first",
    frappeFieldtype: "Text Editor",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.LINK,
    // Searchable: a Link to User or Contact can have hundreds of options, and
    // a native <select> gives no way to find one.
    component: SearchSelect,
    icon: Link2,
    props: {},
    layout: "default",
    frappeFieldtype: "Link",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.CHECKBOX,
    component: Checkbox,
    icon: SquareCheck,
    props: {},
    layout: "inline",
    frappeFieldtype: "Check",
    isBoolean: true,
    isDate: false,
  },
  {
    name: Fieldtype.RATING,
    component: Rating,
    icon: Star,
    props: {},
    layout: "default",
    frappeFieldtype: "Rating",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.TABLE,
    component: Table,
    icon: TableIcon,
    props: {
      options: {
        emptyState: {
          title: "This is a table field",
          description: "Use this field to input a list of items.",
        },
      },
    },
    layout: "custom",
    frappeFieldtype: "Table",
    isBoolean: false,
    isDate: false,
    builderExtras: TableBuilderExtras,
  },
  {
    name: Fieldtype.MULTISELECT,
    component: Multiselect,
    icon: ListChecks,
    props: {},
    layout: "description-first",
    frappeFieldtype: "JSON",
    isBoolean: false,
    isDate: false,
    builderExtras: MultiselectBuilderExtras,
  },
  {
    name: Fieldtype.HEADING_1,
    component: Heading,
    icon: Heading1,
    props: {},
    layout: "heading",
    frappeFieldtype: "HTML",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.HEADING_2,
    component: Heading,
    icon: Heading2,
    props: {},
    layout: "heading",
    frappeFieldtype: "HTML",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.HEADING_3,
    component: Heading,
    icon: Heading3,
    props: {},
    layout: "heading",
    frappeFieldtype: "HTML",
    isBoolean: false,
    isDate: false,
  },
  {
    name: Fieldtype.PAGE_BREAK,
    component: PageBreak,
    icon: SeparatorHorizontal,
    props: {},
    layout: "page-break",
    frappeFieldtype: "Tab Break",
    isBoolean: false,
    isDate: false,
  },
  {
    // FB-15: explanation text between fields; the text is the description.
    name: Fieldtype.PARAGRAPH,
    component: Paragraph,
    icon: Pilcrow,
    props: {},
    layout: "paragraph",
    frappeFieldtype: "HTML",
    isBoolean: false,
    isDate: false,
  },
  {
    // FB-18: single choice as radio buttons.
    name: Fieldtype.RADIO,
    component: Radio,
    icon: CircleDot,
    props: {},
    layout: "default",
    frappeFieldtype: "Select",
    isBoolean: false,
    isDate: false,
  },
  {
    // FB-18: checkbox whose label carries a link (terms, privacy policy).
    name: Fieldtype.CONSENT,
    component: Consent,
    icon: ShieldCheck,
    props: {},
    layout: "consent",
    frappeFieldtype: "Check",
    isBoolean: true,
    isDate: false,
  },
  {
    // FB-28: one checkbox per mailing type, stored in the Compliance Center.
    name: Fieldtype.SUBSCRIPTIONS,
    component: Subscriptions,
    icon: MailCheck,
    props: {},
    layout: "description-first",
    frappeFieldtype: "JSON",
    isBoolean: false,
    isDate: false,
  },
];

export const FIELD_TYPE_MAP = new Map<Fieldtype, FieldTypeDefinition>(
  FIELD_TYPE_DEFINITIONS.map((d) => [d.name, d])
);

export function getFieldTypeDef(
  name: Fieldtype
): FieldTypeDefinition | undefined {
  return FIELD_TYPE_MAP.get(name);
}
