import 'package:geolocator/geolocator.dart';

import 'api.dart';
import 'models.dart';

/// Current position as `{latitude, longitude}` for the API (geo_time votes, nearby events).
Future<Json> currentPosition() async {
  if (!await Geolocator.isLocationServiceEnabled()) {
    throw ApiException(0, 'location', 'Turn on location services');
  }
  var permission = await Geolocator.checkPermission();
  if (permission == LocationPermission.denied) {
    permission = await Geolocator.requestPermission();
  }
  if (permission == LocationPermission.denied ||
      permission == LocationPermission.deniedForever) {
    throw ApiException(0, 'location', 'Location permission is required');
  }
  final position = await Geolocator.getCurrentPosition(
    locationSettings: const LocationSettings(accuracy: LocationAccuracy.high),
  );
  return {'latitude': position.latitude, 'longitude': position.longitude};
}
