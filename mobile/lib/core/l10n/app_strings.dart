import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

final localeProvider = StateProvider<Locale>((ref) => const Locale('en'));

class AppStrings {
  final bool isUrdu;
  const AppStrings(this.isUrdu);

  String get appName => 'StockDost';
  String get greeting => isUrdu ? 'صبح بخیر، علی' : 'Good morning, Ali';
  String get subtitle =>
      isUrdu ? 'سیکھتے رہیں، آگے بڑھتے رہیں۔' : 'Keep learning, keep growing.';
  String get virtualPortfolio => isUrdu ? 'ورچوئل پورٹ فولیو' : 'Virtual Portfolio';
  String get sinceStart => isUrdu ? 'آغاز سے' : 'Since start';
  String get availableCash => isUrdu ? 'دستیاب کیش' : 'Available Cash';
  String get investedValue => isUrdu ? 'سرمایہ کاری کی مالیت' : 'Invested Value';

  String get explore => isUrdu ? 'ایکسپلور' : 'Explore';
  String get replay => isUrdu ? 'ری پلے' : 'Replay';
  String get journal => isUrdu ? 'جرنل' : 'Journal';

  String get todaysInsight => isUrdu ? 'آج کی بصیرت' : "Today's insight";
  String get insightBody => isUrdu
      ? 'آپ کا پورٹ فولیو 4.25% اوپر ہے۔ اپنی اہم ہولڈنگز اور اہداف کا جائزہ لیں۔'
      : 'Your portfolio is up 4.25%. Review your top holdings and goals.';

  String get marketSnapshot => isUrdu ? 'مارکیٹ کا خلاصہ' : 'Market snapshot';
  String get viewAll => isUrdu ? 'سب دیکھیں' : 'View all';
  String get simulationNotice => isUrdu
      ? 'سمولیشن موڈ • کوئی حقیقی رقم یا بروکریج ٹریڈ نہیں'
      : 'Simulation Mode • Paper PKR only, no real trades';

  // Bottom navigation labels
  String get navHome => isUrdu ? 'ہوم' : 'Home';
  String get navMarket => isUrdu ? 'مارکیٹ' : 'Market';
  String get navPortfolio => isUrdu ? 'پورٹ فولیو' : 'Portfolio';
  String get navReplay => isUrdu ? 'ری پلے' : 'Replay';
  String get navCoach => isUrdu ? 'کوچ' : 'Coach';
}
