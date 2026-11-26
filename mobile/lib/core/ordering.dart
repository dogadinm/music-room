/// Dart port of the back-end fractional indexing (app/services/ordering.py), used to place
/// items optimistically while offline. The server recomputes positions when ops are replayed.
const _digits =
    '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz';

String _midpoint(String a, String? b) {
  if (b != null) {
    var common = 0;
    while (common < b.length &&
        (common < a.length ? a[common] : '0') == b[common]) {
      common++;
    }
    if (common > 0) {
      return b.substring(0, common) +
          _midpoint(
            a.length > common ? a.substring(common) : '',
            b.substring(common),
          );
    }
  }
  final digitA = a.isEmpty ? 0 : _digits.indexOf(a[0]);
  final digitB = b == null ? _digits.length : _digits.indexOf(b[0]);
  if (digitB - digitA > 1) return _digits[(digitA + digitB) ~/ 2];
  if (b != null && b.length > 1) return b[0];
  return _digits[digitA] + _midpoint(a.length > 1 ? a.substring(1) : '', null);
}

/// A key sorting strictly between [before] and [after] (null = list edge).
String keyBetween(String? before, String? after) {
  if (before != null && after != null && before.compareTo(after) >= 0) {
    throw ArgumentError('$before must sort before $after');
  }
  return _midpoint(before ?? '', after);
}
