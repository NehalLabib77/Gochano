import 'package:flutter/material.dart';

import '../../core/language.dart';
import '../../widgets/bento/bento_bar.dart';
import '../groups/groups_screen.dart';
import 'campus_community_screen.dart';

/// Tier-3 Community Hub. It deliberately stays student-purpose focused:
/// private study-group resource sharing plus a lightweight campus feed.
class CommunityScreen extends StatelessWidget {
  const CommunityScreen({super.key});

  void _open(BuildContext context, Widget page) {
    Navigator.push(context, MaterialPageRoute(builder: (_) => page));
  }

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: EkLanguage.bangla,
      builder: (context, _, _) => Scaffold(
        backgroundColor: BentoColors.scaffold(context),
        appBar: AppBar(
          backgroundColor: BentoColors.scaffold(context),
          elevation: 0,
          scrolledUnderElevation: 0,
          title: Text(EkLanguage.text('Community', 'কমিউনিটি')),
          actions: const [
            Padding(
              padding: EdgeInsets.only(right: 12),
              child: Center(child: LanguageToggle()),
            ),
          ],
        ),
        body: ListView(
          padding: const EdgeInsets.fromLTRB(18, 10, 18, 118),
          children: [
            BentoLargeCard(
              moduleId: 'study',
              icon: Icons.school_rounded,
              title: EkLanguage.text(
                'Student Community',
                'স্টুডেন্ট কমিউনিটি',
              ),
              subtitle: EkLanguage.text(
                'Share study resources and stay connected to useful campus updates — without turning Gochano into social media.',
                'স্টাডি রিসোর্স শেয়ার করুন এবং প্রয়োজনীয় ক্যাম্পাস আপডেটের সাথে যুক্ত থাকুন—Gochano-কে সোশ্যাল মিডিয়ায় পরিণত না করে।',
              ),
            ),
            const SizedBox(height: 16),
            Row(
              children: [
                Expanded(
                  child: BentoSmallCard(
                    moduleId: 'study',
                    icon: Icons.folder_shared_rounded,
                    title: EkLanguage.text('Note Sharing', 'নোট শেয়ারিং'),
                    subtitle: EkLanguage.text(
                      'Groups & shared resources',
                      'গ্রুপ ও শেয়ার্ড রিসোর্স',
                    ),
                    onTap: () => _open(context, const GroupsScreen()),
                  ),
                ),
                const SizedBox(width: 14),
                Expanded(
                  child: BentoSmallCard(
                    moduleId: 'tasks',
                    icon: Icons.forum_rounded,
                    title: EkLanguage.text(
                      'Campus Community',
                      'ক্যাম্পাস কমিউনিটি',
                    ),
                    subtitle: EkLanguage.text(
                      'Posts, discussions, notices',
                      'পোস্ট, আলোচনা, নোটিশ',
                    ),
                    onTap: () => _open(
                      context,
                      const CampusCommunityScreen(),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            BentoLargeCard(
              moduleId: 'ai',
              icon: Icons.shield_outlined,
              title: EkLanguage.text(
                'Purpose-first community',
                'প্রয়োজনভিত্তিক কমিউনিটি',
              ),
              subtitle: EkLanguage.text(
                'Use the community for academic resources, questions, collaboration and campus information. Public follower/reel-style features are intentionally excluded.',
                'একাডেমিক রিসোর্স, প্রশ্ন, সহযোগিতা ও ক্যাম্পাস তথ্যের জন্য কমিউনিটি ব্যবহার করুন। ফলোয়ার বা রিলস ধরনের ফিচার ইচ্ছাকৃতভাবে রাখা হয়নি।',
              ),
            ),
          ],
        ),
      ),
    );
  }
}
