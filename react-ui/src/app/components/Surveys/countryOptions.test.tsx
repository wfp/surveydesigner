import { groupCountriesByBureau } from "./index";

describe("groupCountriesByBureau", () => {
  it("groups by regional bureau, sorted, with unassigned countries last", () => {
    const groups = groupCountriesByBureau(
      [
        { id: 1, name: "Mali", iso3: "MLI", regional_bureau: "RBD" },
        { id: 2, name: "Haiti", iso3: "HTI", regional_bureau: "RBP" },
        { id: 3, name: "Chad", iso3: "TCD", regional_bureau: "RBD" },
        { id: 4, name: "Atlantis", iso3: "XAT", regional_bureau: "" },
      ],
      "Other",
    );

    expect(
      groups.map((group) => [
        group.label,
        group.options.map((country) => country.iso3),
      ]),
    ).toEqual([
      ["RBD", ["TCD", "MLI"]],
      ["RBP", ["HTI"]],
      ["Other", ["XAT"]],
    ]);
  });
});
