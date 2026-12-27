"""Numbers keep their size, whatever the language does with points and commas."""

from decimal import Decimal

from hypothesis import example, given
from hypothesis import strategies as st
from records import models

from tests.round_trips import DIFFERENT, NOT_TRIED, SAME
from tests_properties.base import LANGUAGES, PropertyTestCase, examples


def units(limit, places=0):
    """
    Whole numbers up to a limit on either side of zero. More often than by chance, they
    are close to where a thousands separator comes in, or end in zeros.
    """
    one = 10**places
    steps = [one * 1000**n for n in range(1, 7) if one * 1000**n < limit - 2]
    return st.one_of(
        st.integers(-limit, limit),
        st.builds(
            lambda sign, step, more: sign * (step + more),
            st.sampled_from([1, -1]),
            st.sampled_from(steps),
            st.integers(-2, 2),
        ),
        st.integers(-(limit // one), limit // one).map(lambda whole: whole * one),
    )


def fixed_point(max_digits, places):
    return units(10**max_digits - 1, places).map(
        lambda number: Decimal(number).scaleb(-places)
    )


WEIGHTS = fixed_point(12, 3)
NUMBERS = st.fixed_dictionaries(
    {
        "whole": st.none() | units(2**31 - 1),
        "big": st.none() | units(2**63 - 1),
        "price": st.none() | fixed_point(12, 2),
        "weight": st.none() | WEIGHTS,
    }
)
# Seen to go wrong once: -1.000 was read as -1, and 1.234,567 as 1234567.
KNOWN = {
    "whole": -1000,
    "big": 1250,
    "price": Decimal("-1234.50"),
    "weight": Decimal("1234.567"),
}
EMPTY = dict.fromkeys(KNOWN)
ZERO = dict.fromkeys(KNOWN, 0)


def in_django(model, language, grouped):
    """
    Django's admin puts localized numbers into boxes for numbers. A browser leaves those
    empty if there's a comma in them, so what Django stores then depends on the value.
    """
    if model is models.Number:
        return SAME
    writes_commas = grouped or (model is models.BoxedNumber and language != "en")
    return NOT_TRIED if writes_commas else SAME


def kept(model, language, grouped):
    def test(self, values):
        with self.example(model, language, grouped):
            obj = self.store(model, **values)
            self.assert_kept(obj, django=in_django(model, language, grouped))

    return test, [KNOWN, EMPTY, ZERO], NUMBERS


def corrected(model, language, grouped):
    is_localized = model is not models.Number
    point = "," if is_localized and language != "en" else "."

    def test(self, values):
        old, new, digits = values
        with self.example(model, language, grouped):
            obj = self.store(model, weight=old)
            typed = f"{new:f}".replace(".", point)
            self.assert_corrected(obj, "weight", f"{digits}x{digits}", typed, new)

    known = (Decimal("1234.567"), Decimal("-1234.568"), 1)
    return test, [known], st.tuples(st.none() | WEIGHTS, WEIGHTS, st.integers(0, 9999))


def in_each_language(case):
    """
    Adds a test for each language, with and without thousands separators, such as
    ``test_kept_german_grouped``. That way none of them depends on chance.
    """
    for language, called in LANGUAGES.items():
        for grouped in (False, True):
            for make in (kept, corrected):
                test, known, strategy = make(case.model, language, grouped)
                end = "grouped" if grouped else "plain"
                # Hypothesis tells tests apart by their names too.
                test.__name__ = f"test_{make.__name__}_{called.lower()}_{end}"
                test.__qualname__ = f"{case.__name__}.{test.__name__}"
                for values in known:
                    test = example(values)(test)
                setattr(case, test.__name__, examples(given(strategy)(test)))
    return case


@in_each_language
class NumberProperties(PropertyTestCase):
    model = models.Number


@in_each_language
class LocalNumberProperties(PropertyTestCase):
    model = models.LocalNumber


@in_each_language
class BoxedNumberProperties(PropertyTestCase):
    model = models.BoxedNumber

    def test_django_loses_what_the_browser_leaves_out(self):
        # "1.234,567" isn't a number to a browser, so Django's box for it is empty.
        with self.example(self.model, "de", grouped=True):
            obj = self.store(self.model, weight=Decimal("1234.567"))
            self.assert_kept(obj, django=DIFFERENT)
            effect = self.outcome(self.django, obj)
            self.assertEqual(
                self.new_values(effect), {f"records.Number {obj.pk} weight": None}
            )
