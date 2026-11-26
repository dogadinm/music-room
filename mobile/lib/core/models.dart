// Plain data classes mapped from the API JSON (see Swagger at /docs).

typedef Json = Map<String, dynamic>;

DateTime? _date(Object? v) => v == null ? null : DateTime.tryParse('$v')?.toLocal();

class UserSummary {
  UserSummary({required this.id, required this.displayName, this.avatarUrl});

  final String id;
  final String displayName;
  final String? avatarUrl;

  factory UserSummary.fromJson(Json j) => UserSummary(
        id: j['id'] as String,
        displayName: j['display_name'] as String,
        avatarUrl: j['avatar_url'] as String?,
      );
}

class Me {
  Me({
    required this.id,
    required this.email,
    required this.emailVerified,
    required this.displayName,
    required this.hasPassword,
    required this.plan,
    required this.linkedProviders,
  });

  final String id;
  final String? email;
  final bool emailVerified;
  final String displayName;
  final bool hasPassword;
  final String plan;
  final List<String> linkedProviders;

  bool get isPremium => plan == 'premium';

  factory Me.fromJson(Json j) => Me(
        id: j['id'] as String,
        email: j['email'] as String?,
        emailVerified: j['email_verified'] as bool? ?? false,
        displayName: j['display_name'] as String,
        hasPassword: j['has_password'] as bool? ?? false,
        plan: j['plan'] as String? ?? 'free',
        linkedProviders: List<String>.from(j['linked_providers'] as List? ?? const []),
      );
}

/// Full profile: four sections with different audiences.
class Profile {
  Profile(this.raw);

  final Json raw;

  String get displayName => raw['display_name'] as String? ?? '';
  Json get publicInfo => Json.from(raw['public_info'] as Map? ?? {});
  Json get friendsInfo => Json.from(raw['friends_info'] as Map? ?? {});
  Json get privateInfo => Json.from(raw['private_info'] as Map? ?? {});
  Json get musicPreferences => Json.from(raw['music_preferences'] as Map? ?? {});
  String get relation => raw['relation'] as String? ?? 'self';
}

class Track {
  Track({
    required this.id,
    required this.title,
    required this.artist,
    this.album,
    this.coverUrl,
    this.previewUrl,
    this.duration = 0,
  });

  final int id;
  final String title;
  final String artist;
  final String? album;
  final String? coverUrl;
  final String? previewUrl;
  final int duration;

  factory Track.fromJson(Json j) => Track(
        id: (j['id'] ?? j['track_id']) as int,
        title: j['title'] as String? ?? '',
        artist: j['artist'] as String? ?? '',
        album: j['album'] as String?,
        coverUrl: j['cover_url'] as String?,
        previewUrl: j['preview_url'] as String?,
        duration: j['duration'] as int? ?? 0,
      );

  Json toPlayerJson() => {
        'track_id': id,
        'title': title,
        'artist': artist,
        'cover_url': coverUrl,
        'preview_url': previewUrl,
      };
}

class EventSummary {
  EventSummary({
    required this.id,
    required this.name,
    required this.owner,
    required this.visibility,
    required this.voteLicense,
    this.myRole,
  });

  final String id;
  final String name;
  final UserSummary owner;
  final String visibility;
  final String voteLicense;
  final String? myRole;

  factory EventSummary.fromJson(Json j) => EventSummary(
        id: j['id'] as String,
        name: j['name'] as String,
        owner: UserSummary.fromJson(j['owner'] as Json),
        visibility: j['visibility'] as String,
        voteLicense: j['vote_license'] as String,
        myRole: j['my_role'] as String?,
      );
}

class EventDetail {
  EventDetail(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  String get name => raw['name'] as String;
  String get description => raw['description'] as String? ?? '';
  String get address => raw['address'] as String? ?? '';
  List<String> get genres => List<String>.from(raw['genres'] as List? ?? const []);
  UserSummary get owner => UserSummary.fromJson(raw['owner'] as Json);
  String get visibility => raw['visibility'] as String;
  String get voteLicense => raw['vote_license'] as String;
  double? get latitude => (raw['latitude'] as num?)?.toDouble();
  double? get longitude => (raw['longitude'] as num?)?.toDouble();
  int? get radiusM => raw['radius_m'] as int?;
  DateTime? get voteStartsAt => _date(raw['vote_starts_at']);
  DateTime? get voteEndsAt => _date(raw['vote_ends_at']);
  String? get myRole => raw['my_role'] as String?;
  bool get isOwner => myRole == 'owner';
  int? get distanceM => raw['distance_m'] as int?;
}

class EventTrack {
  EventTrack(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  Track get track => Track.fromJson(raw);
  int get score => raw['score'] as int;
  String get status => raw['status'] as String;
  bool get votedByMe => raw['voted_by_me'] as bool? ?? false;
  String? get suggestedBy => raw['suggested_by'] as String?;
}

class Queue {
  Queue({required this.nowPlaying, required this.tracks});

  final EventTrack? nowPlaying;
  final List<EventTrack> tracks;

  factory Queue.fromJson(Json j) => Queue(
        nowPlaying: j['now_playing'] == null ? null : EventTrack(j['now_playing'] as Json),
        tracks: [for (final t in j['tracks'] as List) EventTrack(t as Json)],
      );
}

class PlaylistSummary {
  PlaylistSummary(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  String get name => raw['name'] as String;
  UserSummary get owner => UserSummary.fromJson(raw['owner'] as Json);
  String get visibility => raw['visibility'] as String;
  String get editLicense => raw['edit_license'] as String;
  String? get myRole => raw['my_role'] as String?;
}

class PlaylistItem {
  PlaylistItem(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  String get position => raw['position'] as String;
  Track get track => Track.fromJson(raw);
}

class Playlist {
  Playlist(this.raw)
      : items = [for (final i in raw['items'] as List? ?? const []) PlaylistItem(i as Json)],
        version = raw['version'] as int? ?? 0;

  final Json raw;
  final List<PlaylistItem> items;
  int version;

  String get id => raw['id'] as String;
  String get name => raw['name'] as String;
  String get description => raw['description'] as String? ?? '';
  UserSummary get owner => UserSummary.fromJson(raw['owner'] as Json);
  String get visibility => raw['visibility'] as String;
  String get editLicense => raw['edit_license'] as String;
  String? get myRole => raw['my_role'] as String?;
  bool get canEdit => raw['can_edit'] as bool? ?? false;
  bool get isOwner => myRole == 'owner';

  void sortItems() => items.sort((a, b) => a.position.compareTo(b.position));
}

class Device {
  Device(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  String get name => raw['name'] as String;
  String get platform => raw['platform'] as String;
  String get model => raw['model'] as String;
  bool get isCurrent => raw['is_current'] as bool? ?? false;
  DateTime? get lastSeenAt => _date(raw['last_seen_at']);
}

class Delegation {
  Delegation(this.raw);

  final Json raw;

  String get id => raw['id'] as String;
  Json get device => raw['device'] as Json;
  String get deviceId => device['id'] as String;
  String get deviceName => device['name'] as String;
  UserSummary get owner => UserSummary.fromJson(raw['owner'] as Json);
  UserSummary get delegate => UserSummary.fromJson(raw['delegate'] as Json);
  bool get canPlayPause => raw['can_play_pause'] as bool;
  bool get canSkip => raw['can_skip'] as bool;
  bool get canVolume => raw['can_volume'] as bool;
  DateTime? get expiresAt => _date(raw['expires_at']);
}

class PlayerState {
  PlayerState(this.raw);

  final Json raw;

  bool get isPlaying => raw['is_playing'] as bool? ?? false;
  Json? get track => raw['track'] as Json?;
  int get volume => raw['volume'] as int? ?? 100;
  int get positionMs => raw['position_ms'] as int? ?? 0;
}
