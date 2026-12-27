"""Text keeps every line break as it's stored, while something else is saved."""

import re

from hypothesis import example, given
from hypothesis import strategies as st
from records import models

from tests_properties.base import PropertyTestCase, differs_if, examples

BREAKS = st.sampled_from(["\n", "\r\n", "\r"])
# A database can't hold half of a surrogate pair, and PostgreSQL has no NUL.
ANY = st.characters(exclude_categories=["Cs"], exclude_characters="\0\r\n")
# A form takes blanks off both ends, in Django's admin too. See ParityLimitTests in
# tests_roundtrips. So a text here starts and ends with something else.
INK = st.characters(exclude_categories=["Cs", "Cc", "Zs", "Zl", "Zp"])
PIECES = st.one_of(
    st.just(""),
    st.sampled_from(
        ["e\u0301", "שלום עולם", "</textarea><b>", "&lt;&#13;&amp;", " \t", "\u2028"]
    ),
    st.text(ANY, max_size=8),
)


@st.composite
def texts(draw):
    text = draw(INK)
    for line_break, piece in draw(st.lists(st.tuples(BREAKS, PIECES), max_size=8)):
        text += line_break + piece
    return text + draw(INK)


class TextProperties(PropertyTestCase):
    @examples
    @given(long=st.just("") | texts())
    @example(long="a\nb\r\nc\rd")
    @example(long="a\r\r\n\n\rb")
    @example(long="<\n</textarea>\r\nשלום\re\u0301")
    def test_line_breaks_kept(self, long):
        with self.example(models.Text):
            obj = self.store(models.Text, long=long)
            # Django's admin makes all of them "\r\n".
            is_mixed = long != re.sub("\r\n|\r|\n", "\r\n", long)
            self.assert_kept(obj, django=differs_if(is_mixed))
