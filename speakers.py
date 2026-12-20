"""Experimental room-local acoustic clustering (not identity verification)."""
import math
import statistics
import struct
import threading
import unicodedata

_BANDS = (125, 190, 280, 420, 625, 925, 1375, 2000, 2900, 3900)
_PERIOD = 16000
_WINDOW = 640
_MAX_SPEAKERS = 8
_MAX_PROFILES = 8
# Only trained model-free heuristics: not calibrated for actual room speech.
_MATCH, _MARGIN, _NEW = .52, .22, 1.05
_W = tuple(.5 - .5 * math.cos(2 * math.pi * i / (_WINDOW-1)) for i in range(_WINDOW))


def _dist(a,b):
    return math.sqrt(sum((x-y)**2 for x,y in zip(a,b))/len(a))


def _median(vectors):
    return tuple(statistics.median(col) for col in zip(*vectors))


def _spectral(x):
    power = sum(v*v for v in x)
    if power < len(x) * 170**2:
        return None
    y = [v*w for v,w in zip(x,_W)]
    bins = []
    for freq in _BANDS:
        k = 2*math.cos(2*math.pi*freq/_PERIOD)
        a = b = 0.
        for value in y:
            a,b = value+k*a-b,a
        bins.append(math.log1p(150 * max(0.,a*a+b*b-k*a*b)/power))
    return tuple(bins)


def embedding(pcm):
    """Return one acoustic vector (or None), never retaining supplied PCM."""
    if len(pcm) < 16000 or len(pcm) > 256000 or len(pcm)%2:
        return None
    samples = struct.unpack('<' + str(len(pcm)//2) + 'h', pcm)
    stride = max(_WINDOW, len(samples)//24)
    vectors = []
    for i in range(0,len(samples)-_WINDOW+1,stride):
        x = samples[i:i+_WINDOW]
        mean = sum(x)/len(x)
        v = _spectral([n-mean for n in x])
        if v is not None:
            vectors.append(v)
    if len(vectors)<5:
        return None
    center = _median(vectors)
    if statistics.median(_dist(center,v) for v in vectors) > .85:
        return None
    return center


def _name(value):
    if not isinstance(value,str):
        raise ValueError("Invalid name")
    value = value.strip()
    if not value or len(value)>40 or any(unicodedata.category(x).startswith("C") for x in value):
        raise ValueError("Use a name of 1–40 characters without control characters")
    return value


class SpeakerTracker:
    """A room-scoped, memory-only tracker. No audio or vectors leave this object."""
    embedding = staticmethod(embedding)

    def __init__(self):
        self._lock = threading.RLock()
        self.clear()

    def clear(self):
        with self._lock:
            self._tracks = {}
            self._profiles = {}
            self._names = {}
            self._matches = {}
            self._next_track = self._next_profile = 0

    def classify(self, pcm):
        with self._lock:
            vector = embedding(pcm)
            if vector is None:
                return None
            ranked = sorted((_dist(vector,v),key) for key,v in self._tracks.items())
            if (ranked and ranked[0][0] <= _MATCH and
                    (len(ranked) == 1 or ranked[1][0]-ranked[0][0] >= _MARGIN)):
                key = ranked[0][1]
            elif (not ranked or ranked[0][0] >= _NEW) and len(self._tracks)<_MAX_SPEAKERS:
                self._next_track += 1
                key = f"s{self._next_track}"
                self._tracks[key] = vector
            else:
                return None
            scores = sorted((_dist(vector,v),pid) for pid,(_,v) in self._profiles.items())
            # Reevaluate each turn. No automatic identity shown in ambiguous matches.
            if (scores and scores[0][0] <= .33 and
                    (len(scores)==1 or scores[1][0]-scores[0][0] >= .28)):
                self._matches[key] = scores[0][1]
            else:
                self._matches.pop(key,None)
            return key

    def label(self, speaker):
        with self._lock:
            if speaker not in self._tracks:
                return "Unknown"
            if speaker in self._names:
                return self._names[speaker]
            profile = self._profiles.get(self._matches.get(speaker))
            return f"Maybe {profile[0]}" if profile else f"Speaker {speaker[1:]}"

    def rename(self, speaker, name):
        with self._lock:
            if speaker not in self._tracks:
                raise ValueError("Unknown speaker")
            self._names[speaker] = _name(name)

    def speakers(self):
        with self._lock:
            return [dict(id=k,label=self.label(k)) for k in self._tracks]

    def enroll_embedding(self, name, consent, embeddings):
        if consent is not True:
            raise ValueError("Explicit speaker consent is required")
        name = _name(name)
        vectors = [tuple(v) for v in embeddings if v is not None]
        if not (2 <= len(vectors) <= 32):
            raise ValueError("Speak clearly for longer before saving a profile")
        if any(len(v)!=len(_BANDS) or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<20 for x in v) for v in vectors):
            raise ValueError("Invalid acoustic features")
        center = _median(vectors)
        if max(_dist(v,center) for v in vectors) > .75:
            raise ValueError("Voice sample was too inconsistent; try alone in a quiet room")
        with self._lock:
            if len(self._profiles) >= _MAX_PROFILES:
                raise ValueError("Room voice profile limit reached")
            self._next_profile += 1
            key = f"p{self._next_profile}"
            self._profiles[key] = (name, center)
            return key

    def enroll(self, name, consent, pcm):
        if consent is not True:
            raise ValueError("Explicit speaker consent is required")
        window = 64000
        if not 2*window <= len(pcm) <= 32*window:
            raise ValueError("Record at least four seconds of a single consenting speaker")
        return self.enroll_embedding(name, consent, (embedding(pcm[i:i+window]) for i in range(0,len(pcm)-window+1,window)))

    def profiles(self):
        with self._lock:
            return [dict(id=k,name=v[0]) for k,v in self._profiles.items()]

    def delete(self, profile):
        with self._lock:
            if profile not in self._profiles:
                raise ValueError("Unknown voice profile")
            del self._profiles[profile]
            self._matches = {speaker:id for speaker,id in self._matches.items() if id != profile}
