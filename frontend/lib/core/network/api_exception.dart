/// User-facing exception mapping backend HTTP/WS/network failures cleanly.
class ApiException implements Exception {
  const ApiException(
    this.message, {
    this.statusCode,
    this.isUnauthorized = false,
  });

  final String message;
  final int? statusCode;
  final bool isUnauthorized;

  @override
  String toString() => message;
}
