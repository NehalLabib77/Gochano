import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/language.dart';
import '../../core/ui.dart';
import '../../services/api_service.dart';
import '../../widgets/bento/bento_bar.dart';
import 'community_post_screen.dart';

class CampusCommunityScreen extends StatefulWidget {
  const CampusCommunityScreen({super.key});

  @override
  State<CampusCommunityScreen> createState() => _CampusCommunityScreenState();
}

class _CampusCommunityScreenState extends State<CampusCommunityScreen> {
  List<Map<String, dynamic>> _posts = const [];
  bool _loading = true;
  bool _isAdmin = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Map<String, dynamic> _map(dynamic value) =>
      value is Map<String, dynamic>
          ? value
          : Map<String, dynamic>.from(value as Map);

  Future<void> _load() async {
    if (mounted) {
      setState(() {
        _loading = true;
        _error = null;
      });
    }
    try {
      final results = await Future.wait<dynamic>([
        ApiService.listCommunityPosts(),
        ApiService.getCommunityStatus(),
      ]);
      final posts = (results[0] as List<dynamic>).map(_map).toList();
      final status = _map(results[1]);
      if (!mounted) return;
      setState(() {
        _posts = posts;
        _isAdmin = status['isCommunityAdmin'] == true;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _createPost() async {
    final title = TextEditingController();
    final content = TextEditingController();
    var type = 'post';

    try {
      final submit = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => StatefulBuilder(
          builder: (context, setDialogState) {
            final options = <String>[
              'post',
              'discussion',
              if (_isAdmin) 'announcement',
            ];
            return AlertDialog(
              title: Text(EkLanguage.text('Create community post', 'কমিউনিটি পোস্ট তৈরি করুন')),
              content: SizedBox(
                width: 480,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      DropdownButtonFormField<String>(
                        initialValue: type,
                        decoration: InputDecoration(
                          labelText: EkLanguage.text('Post type', 'পোস্টের ধরন'),
                        ),
                        items: options
                            .map(
                              (value) => DropdownMenuItem(
                                value: value,
                                child: Text(_typeLabel(value)),
                              ),
                            )
                            .toList(),
                        onChanged: (value) {
                          if (value != null) setDialogState(() => type = value);
                        },
                      ),
                      const SizedBox(height: 12),
                      TextField(
                        controller: title,
                        maxLength: 140,
                        decoration: InputDecoration(
                          labelText: EkLanguage.text('Title', 'শিরোনাম'),
                        ),
                      ),
                      const SizedBox(height: 8),
                      TextField(
                        controller: content,
                        minLines: 4,
                        maxLines: 8,
                        maxLength: 3000,
                        decoration: InputDecoration(
                          labelText: EkLanguage.text('Message', 'বার্তা'),
                          alignLabelWithHint: true,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(dialogContext, false),
                  child: Text(EkLanguage.text('Cancel', 'বাতিল')),
                ),
                FilledButton(
                  onPressed: () {
                    if (title.text.trim().isEmpty || content.text.trim().isEmpty) {
                      return;
                    }
                    Navigator.pop(dialogContext, true);
                  },
                  child: Text(EkLanguage.text('Publish', 'প্রকাশ করুন')),
                ),
              ],
            );
          },
        ),
      );

      if (submit != true) return;
      await ApiService.createCommunityPost(
        type: type,
        title: title.text.trim(),
        content: content.text.trim(),
      );
      if (!mounted) return;
      showSuccess(
        context,
        EkLanguage.text('Post published.', 'পোস্ট প্রকাশিত হয়েছে।'),
      );
      await _load();
    } catch (e) {
      if (mounted) showError(context, e);
    } finally {
      title.dispose();
      content.dispose();
    }
  }

  Future<void> _deletePost(Map<String, dynamic> post) async {
    final ok = await confirmAction(
      context,
      title: EkLanguage.text('Delete post?', 'পোস্ট মুছবেন?'),
      message: EkLanguage.text(
        'This will also remove its discussion comments.',
        'এর সাথে থাকা আলোচনার মন্তব্যও মুছে যাবে।',
      ),
      action: EkLanguage.text('Delete', 'মুছুন'),
    );
    if (!ok) return;
    try {
      await ApiService.deleteCommunityPost(post['id']?.toString() ?? '');
      await _load();
    } catch (e) {
      if (mounted) showError(context, e);
    }
  }

  String _typeLabel(String type) {
    switch (type) {
      case 'discussion':
        return EkLanguage.text('Discussion', 'আলোচনা');
      case 'announcement':
        return EkLanguage.text('Announcement', 'ঘোষণা');
      default:
        return EkLanguage.text('Post', 'পোস্ট');
    }
  }

  IconData _typeIcon(String type) {
    switch (type) {
      case 'discussion':
        return Icons.question_answer_rounded;
      case 'announcement':
        return Icons.campaign_rounded;
      default:
        return Icons.article_rounded;
    }
  }

  String _date(String raw) {
    final parsed = DateTime.tryParse(raw)?.toLocal();
    return parsed == null ? '' : DateFormat('dd MMM, h:mm a').format(parsed);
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
          title: Text(EkLanguage.text('Campus Community', 'ক্যাম্পাস কমিউনিটি')),
        ),
        floatingActionButton: FloatingActionButton.extended(
          onPressed: _createPost,
          icon: const Icon(Icons.add_rounded),
          label: Text(EkLanguage.text('Post', 'পোস্ট')),
        ),
        body: RefreshIndicator(
          onRefresh: _load,
          child: _body(),
        ),
      ),
    );
  }

  Widget _body() {
    if (_loading && _posts.isEmpty) {
      return const ListView(
        physics: AlwaysScrollableScrollPhysics(),
        children: [
          SizedBox(height: 220),
          Center(child: CircularProgressIndicator()),
        ],
      );
    }
    if (_error != null && _posts.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(24),
        children: [
          const SizedBox(height: 90),
          Icon(Icons.cloud_off_rounded, size: 52, color: BentoColors.onTintMuted(context)),
          const SizedBox(height: 12),
          Text(
            EkLanguage.text(
              'Could not load the campus community.',
              'ক্যাম্পাস কমিউনিটি লোড করা যায়নি।',
            ),
            textAlign: TextAlign.center,
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 17),
          ),
          const SizedBox(height: 8),
          Text(
            _error!,
            textAlign: TextAlign.center,
            style: TextStyle(color: BentoColors.onTintMuted(context)),
          ),
        ],
      );
    }
    if (_posts.isEmpty) {
      return ListView(
        physics: const AlwaysScrollableScrollPhysics(),
        padding: const EdgeInsets.all(24),
        children: [
          const SizedBox(height: 100),
          const Icon(Icons.forum_outlined, size: 56),
          const SizedBox(height: 14),
          Text(
            EkLanguage.text(
              'No community posts yet.',
              'এখনও কোনো কমিউনিটি পোস্ট নেই।',
            ),
            textAlign: TextAlign.center,
            style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 18),
          ),
          const SizedBox(height: 6),
          Text(
            EkLanguage.text(
              'Start a useful campus discussion.',
              'প্রয়োজনীয় একটি ক্যাম্পাস আলোচনা শুরু করুন।',
            ),
            textAlign: TextAlign.center,
          ),
        ],
      );
    }

    return ListView.separated(
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 110),
      itemCount: _posts.length,
      separatorBuilder: (_, _) => const SizedBox(height: 12),
      itemBuilder: (context, index) {
        final post = _posts[index];
        final type = post['type']?.toString() ?? 'post';
        final canDelete = post['canDelete'] == true;
        return BentoCard(
          padding: const EdgeInsets.all(18),
          background: BentoColors.module(context, type == 'announcement' ? 'medicine' : 'study').tint,
          onTap: () async {
            await Navigator.push(
              context,
              MaterialPageRoute(builder: (_) => CommunityPostScreen(post: post)),
            );
            if (mounted) await _load();
          },
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Icon(_typeIcon(type), size: 20),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      _typeLabel(type),
                      style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w800),
                    ),
                  ),
                  if (canDelete)
                    IconButton(
                      tooltip: EkLanguage.text('Delete', 'মুছুন'),
                      visualDensity: VisualDensity.compact,
                      onPressed: () => _deletePost(post),
                      icon: const Icon(Icons.delete_outline_rounded, size: 20),
                    ),
                ],
              ),
              const SizedBox(height: 10),
              Text(
                post['title']?.toString() ?? '',
                style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w900),
              ),
              const SizedBox(height: 6),
              Text(
                post['content']?.toString() ?? '',
                maxLines: 4,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(height: 1.4, color: BentoColors.onTintMuted(context)),
              ),
              const SizedBox(height: 14),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${post['authorName'] ?? 'Student'} · ${_date(post['createdAtIso']?.toString() ?? '')}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 11, color: BentoColors.onTintMuted(context)),
                    ),
                  ),
                  const Icon(Icons.chat_bubble_outline_rounded, size: 16),
                  const SizedBox(width: 5),
                  Text('${post['commentCount'] ?? 0}'),
                ],
              ),
            ],
          ),
        );
      },
    );
  }
}
